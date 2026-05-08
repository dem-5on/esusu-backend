import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.user import LinkPayoutMethodRequest
from app.services import auth_service, user_service


class FakeAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return FakeAcquire(self.conn)


class FakeConnection:
    def __init__(self, row=None, execute_result="UPDATE 1"):
        self.row = row
        self.execute_result = execute_result
        self.fetchrow_calls = []
        self.execute_calls = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        return self.row

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return self.execute_result


class SequenceFakeConnection(FakeConnection):
    def __init__(self, rows):
        super().__init__(row=None)
        self.rows = list(rows)

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if not self.rows:
            raise AssertionError(f"No fake row left for query: {query}")
        return self.rows.pop(0)


class FakeSupabaseAdmin:
    def __init__(self):
        self.auth = self
        self.admin = self
        self.updates = []

    def update_user_by_id(self, user_id: str, payload: dict):
        self.updates.append((user_id, payload))


@pytest.mark.asyncio
async def test_link_payout_method_links_momo_and_clears_bank_fields():
    conn = FakeConnection(
        row={
            "payout_method_type": "momo",
            "momo_number": "233551234567",
            "momo_provider": "mtn_gh",
            "bank_id": None,
            "bank_account_name": None,
            "bank_account_number": None,
        }
    )

    result = await user_service.link_payout_method(
        FakePool(conn),
        "user-1",
        LinkPayoutMethodRequest(
            link_type="momo",
            momo_number="055 123 4567",
            momo_provider="mtn_gh",
        ),
    )

    assert result["success"] is True
    assert result["payout_method_type"] == "momo"
    assert result["momo_number"] == "233551234567"
    assert result["bank_account_number"] is None

    query, args = conn.fetchrow_calls[0]
    assert "bank_id = NULL" in query
    assert args == ("233551234567", "mtn_gh", "user-1")


@pytest.mark.asyncio
async def test_link_payout_method_links_bank_and_clears_momo_fields():
    conn = FakeConnection(
        row={
            "payout_method_type": "bank",
            "momo_number": None,
            "momo_provider": None,
            "bank_id": "ecobank",
            "bank_account_name": "Ama Mensah",
            "bank_account_number": "1234567890",
        }
    )

    result = await user_service.link_payout_method(
        FakePool(conn),
        "user-1",
        LinkPayoutMethodRequest(
            link_type="bank",
            bank_id=" ecobank ",
            bank_account_name=" Ama Mensah ",
            bank_account_number="1234 567 890",
        ),
    )

    assert result["success"] is True
    assert result["payout_method_type"] == "bank"
    assert result["bank_account_name"] == "Ama Mensah"
    assert result["bank_account_number"] == "1234567890"
    assert result["momo_number"] is None

    query, args = conn.fetchrow_calls[0]
    assert "momo_number = NULL" in query
    assert args == ("ecobank", "Ama Mensah", "1234567890", "user-1")


@pytest.mark.asyncio
async def test_link_payout_method_raises_when_user_not_found():
    with pytest.raises(ValueError, match="User not found"):
        await user_service.link_payout_method(
            FakePool(FakeConnection(row=None)),
            "missing-user",
            LinkPayoutMethodRequest(
                link_type="bank",
                bank_id="ecobank",
                bank_account_name="Ama Mensah",
                bank_account_number="1234567890",
            ),
        )


@pytest.mark.asyncio
async def test_unlink_payout_method_raises_when_user_not_found():
    with pytest.raises(ValueError, match="User not found"):
        await user_service.unlink_payout_method(
            FakePool(FakeConnection(execute_result="UPDATE 0")),
            "missing-user",
        )


@pytest.mark.asyncio
async def test_issue_otp_to_phone_sends_code_to_linked_number(monkeypatch):
    sent_messages = []
    conn = FakeConnection(row={"otp_expires_at": None})

    monkeypatch.setattr(auth_service, "generate_otp", lambda: "123456")

    async def fake_send_sms(phone: str, otp: str):
        sent_messages.append((phone, otp))

    monkeypatch.setattr(auth_service, "send_sms_otp", fake_send_sms)

    result = await auth_service.issue_otp_to_phone(
        FakePool(conn),
        "user-1",
        "055 123 4567",
    )

    assert result == {"masked_phone": "+233 XX XXX 4567"}
    assert sent_messages == [("233551234567", "123456")]
    assert conn.execute_calls[0][1][0] == "123456"
    assert conn.execute_calls[0][1][2] == "233551234567"
    assert conn.execute_calls[0][1][3] == "user-1"


@pytest.mark.asyncio
async def test_verify_otp_for_phone_requires_matching_target_phone():
    conn = SequenceFakeConnection([
        {"otp_phone_number": "233551234567"},
        {
            "otp_code": "123456",
            "otp_expires_at": auth_service.datetime.now(auth_service.timezone.utc) + auth_service.timedelta(minutes=5),
        },
    ])
    supabase_admin = FakeSupabaseAdmin()

    await auth_service.verify_otp_for_phone(
        FakePool(conn),
        supabase_admin,
        "user-1",
        "123456",
        "055 123 4567",
    )

    assert conn.execute_calls[0][1] == ("user-1",)
    assert supabase_admin.updates == [("user-1", {"email_confirm": True})]


@pytest.mark.asyncio
async def test_verify_otp_for_phone_rejects_different_target_phone():
    conn = SequenceFakeConnection([{"otp_phone_number": "233551234567"}])

    with pytest.raises(ValueError, match="request a new code"):
        await auth_service.verify_otp_for_phone(
            FakePool(conn),
            FakeSupabaseAdmin(),
            "user-1",
            "123456",
            "055 765 4321",
        )
