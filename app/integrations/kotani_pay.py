from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4


@dataclass(frozen=True)
class KotaniCollectionRequest:
    user_id: str
    group_id: str
    round_number: int
    momo_number: str
    momo_provider: str
    amount: Decimal
    currency: str = "GHS"


@dataclass(frozen=True)
class KotaniCollectionResult:
    reference: str
    status: str
    message: str


@dataclass(frozen=True)
class KotaniOfframpRequest:
    user_id: str
    group_id: str
    round_number: int
    momo_number: str
    momo_provider: str
    amount: Decimal
    currency: str = "GHS"


@dataclass(frozen=True)
class KotaniOfframpResult:
    reference: str
    momo_transaction_id: str
    status: str
    message: str


class KotaniPayClient:
    """
    Provider boundary for MoMo collection. The default implementation is a
    local stub so contribution records can be built before live Kotani access.
    """

    async def initiate_collection(self, request: KotaniCollectionRequest) -> KotaniCollectionResult:
        return KotaniCollectionResult(
            reference=f"mock-kotani-{uuid4()}",
            status="pending",
            message="MoMo debit request initiated.",
        )

    async def initiate_offramp(self, request: KotaniOfframpRequest) -> KotaniOfframpResult:
        reference = f"mock-kotani-offramp-{uuid4()}"
        return KotaniOfframpResult(
            reference=reference,
            momo_transaction_id=reference,
            status="completed",
            message="Payout sent to linked MoMo account.",
        )
