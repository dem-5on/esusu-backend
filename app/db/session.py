import asyncpg
import logging
from urllib.parse import urlparse
from app.core.config import settings

logger = logging.getLogger(__name__)

# Raw asyncpg connection pool — lightweight, no ORM needed for early-stage features
_pool: asyncpg.Pool | None = None


async def _create_pool_from_url(raw_url: str) -> asyncpg.Pool:
    raw = raw_url.replace("postgresql+asyncpg://", "postgresql://")
    parsed = urlparse(raw)
    host = parsed.hostname
    port = parsed.port or 5432
    database = parsed.path.lstrip("/")

    logger.info(
        "[db] Opening pool: env=%s host=%s port=%s db=%s user=%s",
        settings.APP_ENV,
        host,
        port,
        database,
        parsed.username,
    )

    try:
        return await asyncpg.create_pool(
            dsn=raw,
            ssl="require",
            min_size=1,
            max_size=10,
            timeout=15,
            command_timeout=30,
        )
    except TimeoutError as exc:
        hint = (
            "Database connection timed out. Check your Supabase connection strings. "
            "For local development, DATABASE_DIRECT_URL should usually be "
            "'db.<project-ref>.supabase.co:5432', while the pooled DATABASE_URL "
            "usually uses 'pooler.supabase.com:6543'."
        )
        logger.error("[db] %s", hint)
        raise RuntimeError(hint) from exc


async def create_pool() -> asyncpg.Pool:
    return await _create_pool_from_url(settings.DATABASE_URL)


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await create_pool()
    return _pool


async def close_pool():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
