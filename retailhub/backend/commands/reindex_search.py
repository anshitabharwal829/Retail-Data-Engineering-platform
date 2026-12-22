"""Rebuild the Meilisearch index from MySQL:  python -m commands.reindex_search"""

import asyncio

from app.database import SessionLocal, engine
from app.services.search import reindex


async def main() -> None:
    try:
        async with SessionLocal() as session:
            print(f"indexed {await reindex(session)} products")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
