from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from asyncpg import Pool
from eth_account import Account

from app.core.config import settings

logger = logging.getLogger(__name__)


class WalletSecretStore(Protocol):
    async def put_private_key(self, user_id: str, private_key: str) -> str:
        ...

    async def get_private_key(self, user_id: str) -> str:
        ...


@dataclass
class WalletProvisionResult:
    user_id: str
    address: str
    created: bool


class DevFileWalletSecretStore:
    """
    Local-development secret store. Production should replace this with a KMS,
    HSM, Vault, or cloud secrets manager implementation.
    """

    def __init__(self, directory: str):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)

    def _path(self, user_id: str) -> Path:
        safe_user_id = user_id.replace("/", "_")
        return self.directory / f"{safe_user_id}.key"

    async def put_private_key(self, user_id: str, private_key: str) -> str:
        path = self._path(user_id)
        with path.open("w", encoding="utf-8") as file:
            file.write(private_key)
        os.chmod(path, 0o600)
        return f"dev_file:{path.name}"

    async def get_private_key(self, user_id: str) -> str:
        path = self._path(user_id)
        if not path.exists():
            raise ValueError("Wallet private key not found for user.")
        return path.read_text(encoding="utf-8").strip()


def get_wallet_secret_store() -> WalletSecretStore:
    if settings.WALLET_SECRET_BACKEND == "dev_file":
        return DevFileWalletSecretStore(settings.DEV_WALLET_SECRET_DIR)
    raise RuntimeError(f"Unsupported wallet secret backend: {settings.WALLET_SECRET_BACKEND}")


def generate_celo_wallet() -> tuple[str, str]:
    account = Account.create()
    return account.address, account.key.hex()


async def ensure_user_wallet(
    pool: Pool,
    user_id: str,
    secret_store: WalletSecretStore | None = None,
) -> WalletProvisionResult:
    secret_store = secret_store or get_wallet_secret_store()

    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                SELECT id, celo_wallet_address
                FROM users
                WHERE id = $1
                FOR UPDATE
                """,
                user_id,
            )
            if not row:
                raise ValueError("User not found.")
            if row["celo_wallet_address"]:
                return WalletProvisionResult(
                    user_id=user_id,
                    address=row["celo_wallet_address"],
                    created=False,
                )

            address, private_key = generate_celo_wallet()
            await secret_store.put_private_key(user_id, private_key)
            await conn.execute(
                """
                UPDATE users
                SET celo_wallet_address = $1,
                    updated_at = NOW()
                WHERE id = $2
                """,
                address,
                user_id,
            )

    logger.info("[wallet] Provisioned custodial Celo wallet for user %s", user_id)
    return WalletProvisionResult(user_id=user_id, address=address, created=True)


async def get_user_private_key(user_id: str, secret_store: WalletSecretStore | None = None) -> str:
    secret_store = secret_store or get_wallet_secret_store()
    return await secret_store.get_private_key(user_id)
