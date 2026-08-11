import sys
from pathlib import Path
from types import SimpleNamespace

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
    def __init__(self, row=None, execute_result="UPDATE 1", fetchval_results=None):
        self.row = row
        self.execute_result = execute_result
        self.fetchval_results = list(fetchval_results or [])
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.execute_calls = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        return self.row

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return self.execute_result

    async def fetchval(self, query: str, *args):
        self.fetchval_calls.append((query, args))
        if self.fetchval_results:
            return self.fetchval_results.pop(0)
        return None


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
        self.deleted_users = []

    def delete_user(self, user_id: str):
        self.deleted_users.append(user_id)


class FakeSupabaseAnon:
    def __init__(self, user_id: str = "user-1", session=None):
        self.auth = self
        self.user_id = user_id
        self.session = session
        self.sign_up_calls = []

    def sign_up(self, payload: dict):
        self.sign_up_calls.append(payload)
        return SimpleNamespace(
            user=SimpleNamespace(id=self.user_id),
            session=self.session,
        )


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
    await auth_service.verify_otp_for_phone(
        FakePool(conn),
        "user-1",
        "123456",
        "055 123 4567",
    )

    assert conn.execute_calls[0][1] == ("user-1",)


@pytest.mark.asyncio
async def test_verify_otp_for_phone_rejects_different_target_phone():
    conn = SequenceFakeConnection([{"otp_phone_number": "233551234567"}])

    with pytest.raises(ValueError, match="request a new code"):
        await auth_service.verify_otp_for_phone(
            FakePool(conn),
            "user-1",
            "123456",
            "055 765 4321",
        )


@pytest.mark.asyncio
async def test_register_user_uses_supabase_email_confirmation_flow(monkeypatch):
    conn = FakeConnection(fetchval_results=[None, None])
    supabase_anon = FakeSupabaseAnon()
    supabase_admin = FakeSupabaseAdmin()
    wallet_users = []

    async def fake_ensure_wallet(_pool, user_id: str):
        wallet_users.append(user_id)

    monkeypatch.setattr(auth_service.wallet_service, "ensure_user_wallet", fake_ensure_wallet)

    result = await auth_service.register_user(
        supabase_anon,
        supabase_admin,
        FakePool(conn),
        auth_service.RegisterRequest(
            full_name="Ama Mensah",
            email="AMA@example.com",
            phone="055 123 4567",
            whatsapp="055 123 4567",
            password="strong-password",
        ),
    )

    assert result.user_id == "user-1"
    assert result.message == "Account created. Please verify your email to continue."
    assert wallet_users == ["user-1"]
    assert supabase_admin.deleted_users == []
    assert supabase_anon.sign_up_calls == [
        {
            "email": "ama@example.com",
            "password": "strong-password",
            "options": {
                "data": {
                    "full_name": "Ama Mensah",
                    "phone": "233551234567",
                    "whatsapp": "233551234567",
                }
            },
        }
    ]
    insert_query, insert_args = conn.execute_calls[0]
    assert "INSERT INTO users" in insert_query
    assert insert_args == (
        "user-1",
        "Ama Mensah",
        "ama@example.com",
        "233551234567",
        "233551234567",
    )


@pytest.mark.asyncio
async def test_register_user_fails_closed_when_email_confirmation_is_disabled(monkeypatch):
    conn = FakeConnection(fetchval_results=[None, None])
    supabase_admin = FakeSupabaseAdmin()

    async def fail_if_wallet_is_created(*_args):
        raise AssertionError("Wallet must not be created for an unverified account")

    monkeypatch.setattr(
        auth_service.wallet_service,
        "ensure_user_wallet",
        fail_if_wallet_is_created,
    )

    with pytest.raises(RuntimeError, match="email confirmation must be enabled"):
        await auth_service.register_user(
            FakeSupabaseAnon(session=object()),
            supabase_admin,
            FakePool(conn),
            auth_service.RegisterRequest(
                full_name="Ama Mensah",
                email="ama@example.com",
                phone="055 123 4567",
                whatsapp="055 123 4567",
                password="strong-password",
            ),
        )

    assert supabase_admin.deleted_users == ["user-1"]
    assert conn.execute_calls == []
