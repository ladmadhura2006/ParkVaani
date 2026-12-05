from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import settings


class MongoManager:
    client: AsyncMongoClient | None = None
    db: AsyncDatabase | None = None


mongo = MongoManager()


async def ensure_indexes(db: AsyncDatabase) -> None:
    """Create required MongoDB indexes idempotently at startup."""
    await db["users"].create_index("email", unique=True)
    await db["tasks"].create_index("owner_id")
    await db["notes"].create_index("owner_id")
    await db["events"].create_index("owner_id")
    await db["categories"].create_index("owner_id")
    await db["preferences"].create_index("owner_id", unique=True)
    await db["conversations"].create_index("owner_id")
    await db["documents"].create_index("owner_id")


async def connect_to_mongo() -> None:
    mongo.client = AsyncMongoClient(settings.MONGODB_URI)
    mongo.db = mongo.client[settings.MONGODB_DB_NAME]
    await mongo.client.admin.command("ping")
    await ensure_indexes(mongo.db)


async def close_mongo_connection() -> None:
    if mongo.client is not None:
        await mongo.client.close()
        mongo.client = None
        mongo.db = None


def get_db() -> AsyncDatabase:
    if mongo.db is None:
        raise RuntimeError("Database connection is not initialized.")
    return mongo.db
