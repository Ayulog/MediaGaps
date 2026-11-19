"""Deterministic JSON hashing and UTC timestamps shared across services."""
from datetime import datetime, timezone
import hashlib
import json


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    ).hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat()
