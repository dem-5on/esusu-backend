import asyncio
from app.db.session import get_pool

async def main():
    pool = await get_pool()
    async with pool.acquire() as conn:
        users = await conn.fetch("SELECT id, email, full_name FROM users;")
        for u in users:
            print(dict(u))

asyncio.run(main())
