from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from asyncpg import Pool
from eth_account import Account
from web3 import Web3

from app.core.config import settings
from app.services import wallet_service

logger = logging.getLogger(__name__)


FREQUENCY_SECONDS = {
    "daily": 24 * 60 * 60,
    "weekly": 7 * 24 * 60 * 60,
    "monthly": 30 * 24 * 60 * 60,
}


@dataclass
class TransactionResult:
    tx_hash: str
    from_address: str
    to_address: str
    contract_address: str | None = None
    event_id: int | None = None


class BlockchainService:
    def __init__(
        self,
        *,
        web3: Web3 | None = None,
        pool: Pool | None = None,
        secret_store: wallet_service.WalletSecretStore | None = None,
    ):
        self.web3 = web3 or Web3(Web3.HTTPProvider(settings.CELO_RPC_URL))
        self.pool = pool
        self.secret_store = secret_store
        self.chain_id = settings.CELO_CHAIN_ID

    def group_id_to_bytes32(self, group_id: str) -> bytes:
        return self.web3.keccak(text=str(group_id))

    def category_to_bytes32(self, category: str) -> bytes:
        return self.web3.keccak(text=category.strip().lower())

    def amount_to_token_units(self, amount: Decimal | int | str, decimals: int = 18) -> int:
        return int(Decimal(str(amount)) * (Decimal(10) ** decimals))

    def _artifact_path(self, contract_name: str) -> Path:
        artifacts_dir = Path(settings.CONTRACTS_ARTIFACTS_DIR)
        if not artifacts_dir.is_absolute():
            artifacts_dir = Path(__file__).resolve().parents[2] / artifacts_dir
        return artifacts_dir / "contracts" / f"{contract_name}.sol" / f"{contract_name}.json"

    def _load_abi(self, contract_name: str) -> list[dict[str, Any]]:
        path = self._artifact_path(contract_name)
        if not path.exists():
            raise RuntimeError(f"Contract artifact not found: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return data["abi"]

    def contract(self, contract_name: str, address: str):
        return self.web3.eth.contract(
            address=Web3.to_checksum_address(address),
            abi=self._load_abi(contract_name),
        )

    def group_factory(self):
        if not settings.GROUP_FACTORY_CONTRACT_ADDRESS:
            raise RuntimeError("GROUP_FACTORY_CONTRACT_ADDRESS is not configured.")
        return self.contract("GroupFactory", settings.GROUP_FACTORY_CONTRACT_ADDRESS)

    def susu_group(self, group_contract_address: str):
        return self.contract("SusuGroup", group_contract_address)

    def stable_token(self):
        if not settings.CGHS_TOKEN_ADDRESS:
            raise RuntimeError("CGHS_TOKEN_ADDRESS is not configured.")
        return self.web3.eth.contract(
            address=Web3.to_checksum_address(settings.CGHS_TOKEN_ADDRESS),
            abi=self._erc20_abi(),
        )

    def _erc20_abi(self) -> list[dict[str, Any]]:
        return [
            {
                "constant": False,
                "inputs": [{"name": "spender", "type": "address"}, {"name": "amount", "type": "uint256"}],
                "name": "approve",
                "outputs": [{"name": "", "type": "bool"}],
                "type": "function",
            },
            {
                "constant": True,
                "inputs": [{"name": "owner", "type": "address"}],
                "name": "balanceOf",
                "outputs": [{"name": "", "type": "uint256"}],
                "type": "function",
            },
        ]

    def _account_from_private_key(self, private_key: str):
        return Account.from_key(private_key)

    def _native_wei(self, amount_celo: str) -> int:
        return self.web3.to_wei(str(Decimal(amount_celo)), "ether")

    def _build_transaction(self, function_call, from_address: str) -> dict[str, Any]:
        checksum_from = Web3.to_checksum_address(from_address)
        tx = function_call.build_transaction(
            {
                "from": checksum_from,
                "nonce": self.web3.eth.get_transaction_count(checksum_from),
                "chainId": self.chain_id,
                "gasPrice": self.web3.eth.gas_price,
            }
        )
        tx.setdefault("gas", self.web3.eth.estimate_gas(tx))
        return tx

    def _sign_and_send(self, function_call, private_key: str) -> TransactionResult:
        account = self._account_from_private_key(private_key)
        tx = self._build_transaction(function_call, account.address)
        signed = self.web3.eth.account.sign_transaction(tx, private_key=private_key)
        raw_tx = getattr(signed, "raw_transaction", None) or signed.rawTransaction
        tx_hash = self.web3.eth.send_raw_transaction(raw_tx)
        return TransactionResult(
            tx_hash=tx_hash.hex(),
            from_address=account.address,
            to_address=tx.get("to") or "",
        )

    def _transaction_receipt(self, tx_hash: str):
        return self.web3.eth.wait_for_transaction_receipt(tx_hash)

    def _send_native(self, to_address: str, amount_wei: int, private_key: str) -> TransactionResult:
        account = self._account_from_private_key(private_key)
        checksum_to = Web3.to_checksum_address(to_address)
        tx = {
            "from": account.address,
            "to": checksum_to,
            "value": amount_wei,
            "nonce": self.web3.eth.get_transaction_count(account.address),
            "chainId": self.chain_id,
            "gasPrice": self.web3.eth.gas_price,
            "gas": 21000,
        }
        signed = self.web3.eth.account.sign_transaction(tx, private_key=private_key)
        raw_tx = getattr(signed, "raw_transaction", None) or signed.rawTransaction
        tx_hash = self.web3.eth.send_raw_transaction(raw_tx)
        return TransactionResult(tx_hash=tx_hash.hex(), from_address=account.address, to_address=checksum_to)

    def _platform_private_key(self) -> str:
        if not settings.PLATFORM_WALLET_PRIVATE_KEY:
            raise RuntimeError("PLATFORM_WALLET_PRIVATE_KEY is not configured.")
        return settings.PLATFORM_WALLET_PRIVATE_KEY

    def _gas_funder_private_key(self) -> str:
        return settings.GAS_FUNDER_PRIVATE_KEY or self._platform_private_key()

    def ensure_gas_balance(self, user_address: str) -> TransactionResult | None:
        min_balance = self._native_wei(settings.USER_GAS_MIN_BALANCE_CELO)
        balance = self.web3.eth.get_balance(Web3.to_checksum_address(user_address))
        if balance >= min_balance:
            return None
        topup_amount = self._native_wei(settings.USER_GAS_TOPUP_AMOUNT_CELO)
        logger.info("[blockchain] Topping up gas for user wallet %s", user_address)
        return self._send_native(user_address, topup_amount, self._gas_funder_private_key())

    async def _user_wallet(self, user_id: str) -> tuple[str, str]:
        if self.pool is None:
            raise RuntimeError("A database pool is required for user wallet actions.")
        wallet = await wallet_service.ensure_user_wallet(self.pool, user_id, self.secret_store)
        private_key = await wallet_service.get_user_private_key(user_id, self.secret_store)
        self.ensure_gas_balance(wallet.address)
        return wallet.address, private_key

    async def approve_stable_token(self, user_id: str, spender: str, amount: int) -> TransactionResult:
        _, private_key = await self._user_wallet(user_id)
        return self._sign_and_send(
            self.stable_token().functions.approve(Web3.to_checksum_address(spender), amount),
            private_key,
        )

    async def contribute(self, user_id: str, group_contract_address: str) -> TransactionResult:
        _, private_key = await self._user_wallet(user_id)
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.contribute(),
            private_key,
        )

    async def create_emergency_request(
        self,
        user_id: str,
        group_contract_address: str,
        amount_token_units: int,
        category: str,
    ) -> TransactionResult:
        _, private_key = await self._user_wallet(user_id)
        result = self._sign_and_send(
            self.susu_group(group_contract_address).functions.createEmergencyRequest(
                amount_token_units,
                self.category_to_bytes32(category),
            ),
            private_key,
        )
        receipt = self._transaction_receipt(result.tx_hash)
        logs = self.susu_group(group_contract_address).events.EmergencyRequestCreated().process_receipt(receipt)
        event_id = int(logs[0]["args"]["requestId"]) if logs else None
        return TransactionResult(
            tx_hash=result.tx_hash,
            from_address=result.from_address,
            to_address=result.to_address,
            event_id=event_id,
        )

    async def vote_on_emergency_request(
        self,
        user_id: str,
        group_contract_address: str,
        request_id: int,
        approve: bool,
    ) -> TransactionResult:
        _, private_key = await self._user_wallet(user_id)
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.voteOnEmergencyRequest(request_id, approve),
            private_key,
        )

    def create_group(
        self,
        *,
        group_id: str,
        admin_address: str,
        contribution_amount_token_units: int,
        round_duration_seconds: int,
        max_members: int,
        emergency_seed_token_units: int,
        emergency_categories: list[str],
        emergency_approval_threshold_percent: int = 67,
        payout_order_type: int = 0,
    ) -> TransactionResult:
        result = self._sign_and_send(
            self.group_factory().functions.createGroup(
                self.group_id_to_bytes32(group_id),
                Web3.to_checksum_address(admin_address),
                contribution_amount_token_units,
                round_duration_seconds,
                max_members,
                emergency_seed_token_units,
                [self.category_to_bytes32(category) for category in emergency_categories],
                emergency_approval_threshold_percent,
                payout_order_type,
            ),
            self._platform_private_key(),
        )
        receipt = self._transaction_receipt(result.tx_hash)
        logs = self.group_factory().events.GroupCreated().process_receipt(receipt)
        contract_address = logs[0]["args"]["groupContract"] if logs else None
        if not contract_address:
            contract_address = self.group_factory().functions.getGroupContract(
                self.group_id_to_bytes32(group_id)
            ).call()
        return TransactionResult(
            tx_hash=result.tx_hash,
            from_address=result.from_address,
            to_address=result.to_address,
            contract_address=contract_address,
        )

    def add_member(self, group_contract_address: str, member_address: str, guarantor_address: str, invite_level: int) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.addMember(
                Web3.to_checksum_address(member_address),
                Web3.to_checksum_address(guarantor_address),
                invite_level,
            ),
            self._platform_private_key(),
        )

    def set_payout_order(self, group_contract_address: str, ordered_addresses: list[str]) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.setPayoutOrder(
                [Web3.to_checksum_address(address) for address in ordered_addresses]
            ),
            self._platform_private_key(),
        )

    def start_cycle(self, group_contract_address: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.startCycle(),
            self._platform_private_key(),
        )

    def close_round(self, group_contract_address: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.closeRound(),
            self._platform_private_key(),
        )

    async def request_close_group(self, group_contract_address: str, admin_user_id: str) -> TransactionResult:
        _, private_key = await self._user_wallet(admin_user_id)
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.requestCloseGroup(),
            private_key,
        )

    async def approve_close_group(self, group_contract_address: str, member_user_id: str) -> TransactionResult:
        _, private_key = await self._user_wallet(member_user_id)
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.approveCloseGroup(),
            private_key,
        )

    def pause_cycle(self, group_contract_address: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.pauseCycle(),
            self._platform_private_key(),
        )

    def resume_cycle(self, group_contract_address: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.resumeCycle(),
            self._platform_private_key(),
        )

    def extend_round_deadline(self, group_contract_address: str, additional_seconds: int) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.extendRoundDeadline(additional_seconds),
            self._platform_private_key(),
        )

    def close_group(self, group_contract_address: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.closeGroup(),
            self._platform_private_key(),
        )

    def execute_swap(self, group_contract_address: str, address_a: str, address_b: str) -> TransactionResult:
        return self._sign_and_send(
            self.susu_group(group_contract_address).functions.executeSwap(
                Web3.to_checksum_address(address_a),
                Web3.to_checksum_address(address_b),
            ),
            self._platform_private_key(),
        )


def round_duration_seconds(frequency: str) -> int:
    try:
        return FREQUENCY_SECONDS[frequency]
    except KeyError as exc:
        raise ValueError("Unsupported group frequency.") from exc
