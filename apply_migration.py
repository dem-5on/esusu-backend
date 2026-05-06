import asyncio
from dotenv import load_dotenv
import os
import asyncpg

load_dotenv()

async def main():
    dsn = os.getenv("DATABASE_URL").replace("postgresql+asyncpg://", "postgresql://")
    pool = await asyncpg.create_pool(dsn)
    with open("supabase/migrations/20260504000010_add_group_photos_bucket.sql", "r") as f:
        sql = f.read()
    async with pool.acquire() as conn:
        await conn.execute(sql)
    print("Migration applied")

asyncio.run(main())
