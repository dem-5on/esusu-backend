import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.v1.routes import platform_config


@pytest.mark.asyncio
async def test_platform_config_uses_env_fee_rate(monkeypatch):
    monkeypatch.setattr(platform_config.settings, "CONTRIBUTION_TRANSACTION_FEE_RATE", "0.025")

    result = await platform_config.get_platform_config()

    assert result["contribution_transaction_fee_rate"] == Decimal("0.025")
    assert result["contribution_transaction_fee_percent"] == Decimal("2.500")
