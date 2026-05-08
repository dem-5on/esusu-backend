from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings


COMMON_REQUIRED = [
    "DATABASE_URL",
    "CELO_RPC_URL",
    "GROUP_FACTORY_CONTRACT_ADDRESS",
    "CGHS_TOKEN_ADDRESS",
    "PLATFORM_WALLET_PRIVATE_KEY",
]


def _missing(names: list[str]) -> list[str]:
    missing: list[str] = []
    for name in names:
        value = getattr(settings, name)
        if value is None or value == "":
            missing.append(name)
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate eSusu worker environment variables.")
    parser.add_argument(
        "process",
        choices=["blockchain-listener", "round-tasks", "gas-monitor"],
        help="Worker process type to validate.",
    )
    args = parser.parse_args()

    required = list(COMMON_REQUIRED)
    if args.process in {"blockchain-listener", "round-tasks"} and not settings.ENABLE_BLOCKCHAIN_SYNC:
        print("ENABLE_BLOCKCHAIN_SYNC must be true for blockchain workers.", file=sys.stderr)
        return 1

    missing = _missing(required)
    if missing:
        print("Missing required environment variables:", file=sys.stderr)
        for name in missing:
            print(f"- {name}", file=sys.stderr)
        return 1

    print(f"{args.process} environment looks valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
