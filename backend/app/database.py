from __future__ import annotations

from functools import lru_cache

from fastapi import HTTPException
from pymongo import MongoClient
from pymongo.database import Database

from app.config import get_settings


@lru_cache(maxsize=1)
def _client(uri: str) -> MongoClient:
    return MongoClient(
        uri,
        serverSelectionTimeoutMS=3000,
        connectTimeoutMS=3000,
        appname="shared-calendar-system",
    )


def get_database() -> Database:
    settings = get_settings()
    if not settings.mongodb_uri:
        raise HTTPException(
            status_code=503,
            detail="MongoDB is not configured. Set MONGODB_URI in backend/.env.",
        )
    return _client(settings.mongodb_uri)[settings.mongodb_database]
