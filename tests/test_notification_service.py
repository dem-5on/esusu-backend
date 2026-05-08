import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import notification_service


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
    def __init__(self, row):
        self.row = row
        self.fetchrow_calls = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        return self.row


@pytest.mark.asyncio
async def test_get_notification_preferences_creates_default_row():
    conn = FakeConnection({
        "whatsapp_enabled": False,
        "sms_enabled": True,
        "in_app_enabled": True,
        "updated_at": None,
    })

    result = await notification_service.get_notification_preferences(FakePool(conn), "user-1")

    assert result == {
        "whatsapp_enabled": False,
        "sms_enabled": True,
        "in_app_enabled": True,
        "whatsapp_available": False,
        "updated_at": None,
    }
    assert "INSERT INTO notification_preferences" in conn.fetchrow_calls[0][0]
    assert conn.fetchrow_calls[0][1] == ("user-1",)


@pytest.mark.asyncio
async def test_update_notification_preferences_updates_partial_fields():
    conn = FakeConnection({
        "whatsapp_enabled": False,
        "sms_enabled": False,
        "in_app_enabled": True,
        "updated_at": None,
    })

    result = await notification_service.update_notification_preferences(
        FakePool(conn),
        "user-1",
        sms_enabled=False,
    )

    assert result["sms_enabled"] is False
    assert result["in_app_enabled"] is True
    assert conn.fetchrow_calls[0][1] == ("user-1", None, False, None)


@pytest.mark.asyncio
async def test_update_notification_preferences_rejects_whatsapp_until_available():
    with pytest.raises(ValueError, match="WhatsApp notifications are not available"):
        await notification_service.update_notification_preferences(
            FakePool(FakeConnection({})),
            "user-1",
            whatsapp_enabled=True,
        )
