import os

from fastapi import HTTPException
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import PyMongoError


_client = None
_database = None
_indexes_ready = False


def get_database():
    global _client, _database, _indexes_ready

    if _database is not None:
        return _database

    mongo_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017").strip()
    if not mongo_uri:
        raise HTTPException(
            status_code=503,
            detail="MongoDB is not configured. Set MONGODB_URI in backend/.env.",
        )

    try:
        if _client is None:
            _client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)

        database = _client["verisense"]
        if not _indexes_ready:
            _client.admin.command("ping")
            database.users.create_index("email", unique=True)
            database.sessions.create_index("expiresAt", expireAfterSeconds=0)
            database.sessions.create_index("tokenHash", unique=True)
            database.analyses.create_index(
                [("userId", ASCENDING), ("analyzedAt", DESCENDING)]
            )
            database.analyses.create_index(
                [
                    ("userId", ASCENDING),
                    ("analysisRunId", ASCENDING),
                    ("postKey", ASCENDING),
                ],
                unique=True,
            )
            _indexes_ready = True
    except PyMongoError as exc:
        if _client is not None:
            _client.close()
        _client = None
        raise HTTPException(
            status_code=503,
            detail="Unable to connect to the VeriSense MongoDB database.",
        ) from exc

    _database = database
    return _database
