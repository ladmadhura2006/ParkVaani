import asyncio

from app.core.config import settings
from app.db.mongo import close_mongo_connection, connect_to_mongo, mongo


async def test_connection() -> int:
    """Verify MongoDB Atlas connectivity using the shared AsyncMongoClient."""
    try:
        await connect_to_mongo()
        if mongo.client is None:
            print("ERROR: MongoDB client was not initialized.")
            return 1
        await mongo.client.admin.command("ping")
        print(
            f"SUCCESS: Connected to MongoDB Atlas! "
            f"(database: {settings.MONGODB_DB_NAME})"
        )
        return 0
    except Exception as exc:
        print(f"ERROR: MongoDB connection failed ({type(exc).__name__}).")
        return 1
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(test_connection()))
