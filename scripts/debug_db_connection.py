#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import socket
import ssl
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import asyncpg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import Settings


@dataclass
class Target:
    label: str
    raw_url: str
    dsn: str
    host: str | None
    port: int
    database: str
    username: str | None
    query: dict[str, str]


def normalize_dsn(raw_url: str) -> str:
    return raw_url.replace("postgresql+asyncpg://", "postgresql://")


def mask_dsn(dsn: str) -> str:
    parsed = urlparse(dsn)
    if parsed.password is None:
        return dsn

    netloc = parsed.netloc.replace(f":{parsed.password}@", ":***@")
    return urlunparse(parsed._replace(netloc=netloc))


def build_target(label: str, raw_url: str) -> Target:
    dsn = normalize_dsn(raw_url)
    parsed = urlparse(dsn)

    return Target(
        label=label,
        raw_url=raw_url,
        dsn=dsn,
        host=parsed.hostname,
        port=parsed.port or 5432,
        database=parsed.path.lstrip("/") or "(default)",
        username=parsed.username,
        query=dict(parse_qsl(parsed.query, keep_blank_values=True)),
    )


def build_transaction_pooler_target_from_direct(target: Target) -> Target | None:
    if not target.host or not target.host.startswith("db.") or target.port != 5432:
        return None

    parsed = urlparse(target.dsn)
    pooler_netloc = parsed.netloc.replace(f"@{target.host}", f"@{target.host}")
    alt = parsed._replace(netloc=pooler_netloc, path="/postgres")
    alt_dsn = urlunparse(alt._replace(netloc=parsed.netloc.replace(f":{target.port}", ":6543")))
    return build_target("TRANSACTION_POOLER_CANDIDATE", alt_dsn)


def build_pooler_6543_candidate(target: Target) -> Target | None:
    if not target.host or "pooler.supabase.com" not in target.host or target.port != 5432:
        return None

    parsed = urlparse(target.dsn)
    if parsed.port is None:
        netloc = parsed.netloc.replace(f"@{target.host}", f"@{target.host}:6543")
    else:
        netloc = parsed.netloc.replace(f":{parsed.port}", ":6543")
    return build_target("POOLER_6543_CANDIDATE", urlunparse(parsed._replace(netloc=netloc)))


def infer_role(target: Target) -> str:
    host = target.host or ""
    if "pooler.supabase.com" in host and target.port == 5432:
        return "pooler_session"
    if "pooler.supabase.com" in host and target.port == 6543:
        return "pooler_transaction"
    if host.startswith("db.") and target.port == 6543:
        return "pooler_transaction"
    if host.startswith("db.") and target.port == 5432:
        return "direct"
    return "unknown"


def endpoint_warnings(target: Target) -> list[str]:
    warnings: list[str] = []
    role = infer_role(target)

    if target.label == "DATABASE_URL" and role == "direct":
        warnings.append(
            "DATABASE_URL looks like a direct connection. The app currently uses DATABASE_URL for runtime traffic."
        )
    if target.label == "DATABASE_DIRECT_URL" and role != "direct":
        warnings.append(
            "DATABASE_DIRECT_URL does not look like a direct connection. It should usually point at db.<project-ref>.supabase.co:5432."
        )
    if target.host is None:
        warnings.append("URL is missing a hostname.")
    if "sslmode" not in target.query:
        warnings.append(
            "URL does not include sslmode=require. The app still forces ssl='require', but adding sslmode=require makes CLI tests consistent."
        )
    if role == "unknown":
        warnings.append(
            "URL shape does not match Supabase's usual direct/session/transaction connection patterns."
        )
    return warnings


async def dns_probe(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    records = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    addresses = sorted({item[4][0] for item in records})
    return addresses


async def dns_probe_detailed(host: str) -> list[tuple[str, str]]:
    loop = asyncio.get_running_loop()
    records = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    detailed: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for family, _, _, _, sockaddr in records:
        family_name = "ipv6" if family == socket.AF_INET6 else "ipv4"
        item = (family_name, sockaddr[0])
        if item not in seen:
            seen.add(item)
            detailed.append(item)

    return detailed


async def tcp_probe(host: str, port: int, timeout: float) -> None:
    reader = writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=timeout,
        )
    finally:
        if writer is not None:
            writer.close()
            await writer.wait_closed()


async def postgres_ssl_request_probe(host: str, port: int, timeout: float) -> str:
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port),
        timeout=timeout,
    )
    try:
        # PostgreSQL SSLRequest packet: Int32(8), Int32(80877103)
        writer.write(struct.pack("!II", 8, 80877103))
        await writer.drain()
        reply = await asyncio.wait_for(reader.readexactly(1), timeout=timeout)
        code = reply.decode("ascii", errors="replace")
        return {
            "S": "server accepts SSL",
            "N": "server rejects SSL",
        }.get(code, f"unexpected response {code!r}")
    finally:
        writer.close()
        await writer.wait_closed()


async def tls_handshake_probe(host: str, port: int, timeout: float) -> str:
    ctx = ssl.create_default_context()
    reader = writer = await asyncio.wait_for(
        asyncio.open_connection(host, port, ssl=ctx, server_hostname=host),
        timeout=timeout,
    )
    try:
        return "TLS handshake succeeded"
    finally:
        writer.close()
        await writer.wait_closed()


async def starttls_postgres_probe(host: str, port: int, timeout: float) -> str:
    ctx = ssl.create_default_context()
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port),
        timeout=timeout,
    )
    try:
        writer.write(struct.pack("!II", 8, 80877103))
        await writer.drain()
        reply = await asyncio.wait_for(reader.readexactly(1), timeout=timeout)
        if reply != b"S":
            return f"server did not accept SSLRequest: {reply!r}"

        transport = writer.transport
        protocol = asyncio.StreamReaderProtocol(reader)
        loop = asyncio.get_running_loop()
        tls_transport = await asyncio.wait_for(
            loop.start_tls(
                transport,
                protocol,
                ctx,
                server_side=False,
                server_hostname=host,
            ),
            timeout=timeout,
        )
        tls_writer = asyncio.StreamWriter(tls_transport, protocol, reader, loop)
        try:
            return "Postgres SSLRequest accepted and TLS upgrade succeeded"
        finally:
            tls_writer.close()
            await tls_writer.wait_closed()
    finally:
        if not writer.is_closing():
            writer.close()
            await writer.wait_closed()


async def asyncpg_probe(target: Target, timeout: float) -> dict[str, Any]:
    conn = await asyncpg.connect(
        dsn=target.dsn,
        ssl="require",
        timeout=timeout,
        command_timeout=timeout,
    )
    try:
        row = await conn.fetchrow(
            """
            select
                current_database() as database_name,
                current_user as current_user,
                inet_server_addr()::text as server_addr,
                inet_server_port() as server_port
            """
        )
        return dict(row or {})
    finally:
        await conn.close()


def print_target_summary(target: Target) -> None:
    print(f"\n=== {target.label} ===")
    print(f"masked_dsn: {mask_dsn(target.dsn)}")
    print(f"host: {target.host}")
    print(f"port: {target.port}")
    print(f"database: {target.database}")
    print(f"user: {target.username}")
    print(f"inferred_role: {infer_role(target)}")
    if target.query:
        print(f"query: {urlencode(target.query)}")
    else:
        print("query: (none)")

    warnings = endpoint_warnings(target)
    if warnings:
        print("warnings:")
        for warning in warnings:
            print(f"  - {warning}")


async def probe_target(target: Target, timeout: float) -> bool:
    print_target_summary(target)

    if not target.host:
        print("result: FAIL")
        print("reason: cannot probe without a hostname")
        return False

    success = True

    print("dns_lookup: running")
    try:
        addresses = await dns_probe(target.host)
        print(f"dns_lookup: OK -> {', '.join(addresses)}")
    except Exception as exc:
        success = False
        print(f"dns_lookup: FAIL -> {type(exc).__name__}: {exc}")

    print("dns_lookup_detailed: running")
    try:
        detailed = await dns_probe_detailed(target.host)
        rendered = ", ".join(f"{family}:{addr}" for family, addr in detailed)
        print(f"dns_lookup_detailed: OK -> {rendered}")
    except Exception as exc:
        success = False
        print(f"dns_lookup_detailed: FAIL -> {type(exc).__name__}: {exc}")

    print(f"tcp_connect:{target.port}: running")
    try:
        await tcp_probe(target.host, target.port, timeout)
        print(f"tcp_connect:{target.port}: OK")
    except Exception as exc:
        success = False
        print(f"tcp_connect:{target.port}: FAIL -> {type(exc).__name__}: {exc}")

    print("postgres_ssl_request: running")
    try:
        result = await postgres_ssl_request_probe(target.host, target.port, timeout)
        print(f"postgres_ssl_request: OK -> {result}")
    except Exception as exc:
        success = False
        print(f"postgres_ssl_request: FAIL -> {type(exc).__name__}: {exc}")

    transport_ok = True

    print("tls_handshake: running")
    try:
        result = await tls_handshake_probe(target.host, target.port, timeout)
        print(f"tls_handshake: OK -> {result}")
    except Exception as exc:
        transport_ok = False
        print(f"tls_handshake: INFO -> {type(exc).__name__}: {exc}")

    print("postgres_starttls: running")
    try:
        result = await starttls_postgres_probe(target.host, target.port, timeout)
        print(f"postgres_starttls: OK -> {result}")
    except Exception as exc:
        transport_ok = False
        print(f"postgres_starttls: INFO -> {type(exc).__name__}: {exc}")

    print("asyncpg_connect: running")
    try:
        details = await asyncpg_probe(target, timeout)
        print("asyncpg_connect: OK")
        print(
            "server_details: "
            f"db={details.get('database_name')} "
            f"user={details.get('current_user')} "
            f"server={details.get('server_addr')}:{details.get('server_port')}"
        )
    except Exception as exc:
        success = False
        print(f"asyncpg_connect: FAIL -> {type(exc).__name__}: {exc}")

    if not transport_ok:
        print(
            "note: low-level TLS probes can fail even when asyncpg works, because "
            "Supabase/Postgres uses a PostgreSQL-specific SSL negotiation and certificate handling path."
        )

    print(f"result: {'PASS' if success else 'FAIL'}")
    return success


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Debug Supabase/Postgres connectivity outside the FastAPI app."
    )
    parser.add_argument(
        "--target",
        choices=("pooled", "direct", "both"),
        default="both",
        help="Which configured URL to probe.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Timeout in seconds for TCP and asyncpg connection attempts.",
    )
    return parser.parse_args()


def selected_targets(args: argparse.Namespace, settings: Settings) -> list[Target]:
    targets: list[Target] = []
    if args.target in {"pooled", "both"}:
        pooled = build_target("DATABASE_URL", settings.DATABASE_URL)
        targets.append(pooled)
        alt = build_pooler_6543_candidate(pooled)
        if alt is not None:
            targets.append(alt)
    if args.target in {"direct", "both"}:
        direct = build_target("DATABASE_DIRECT_URL", settings.DATABASE_DIRECT_URL)
        targets.append(direct)
        alt = build_transaction_pooler_target_from_direct(direct)
        if alt is not None:
            targets.append(alt)
    return targets


async def main() -> int:
    args = parse_args()
    settings = Settings(
        _env_file=PROJECT_ROOT / ".env",
        _env_file_encoding="utf-8",
    )

    print(f"project_root: {PROJECT_ROOT}")
    print(f"app_env: {settings.APP_ENV}")
    print(f"timeout_seconds: {args.timeout}")

    targets = selected_targets(args, settings)
    results = [await probe_target(target, args.timeout) for target in targets]

    if len(targets) == 2 and targets[0].dsn == targets[1].dsn:
        print("\nwarning: DATABASE_URL and DATABASE_DIRECT_URL are identical.")

    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
