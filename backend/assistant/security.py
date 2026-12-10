import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path


def authenticate(token: str, configured_hashes: str) -> str | None:
    if len(token) < 32 or len(token) > 256:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    if any(hmac.compare_digest(digest, item.strip()) for item in configured_hashes.split(",")):
        return digest
    return None


class RateLimiter:
    """Shared SQLite fixed windows; keyed by hashes, never messages or raw IPs."""
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS limits (key TEXT, window INTEGER, n INTEGER, PRIMARY KEY(key,window))")

    def allow(self, key: str, maximum: int, period: int = 60) -> bool:
        window = int(time.time()) // period
        with sqlite3.connect(self.path, timeout=5) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM limits WHERE window < ?", (window - 1,))
            row = db.execute("SELECT n FROM limits WHERE key=? AND window=?", (key, window)).fetchone()
            if row and row[0] >= maximum:
                return False
            db.execute("INSERT INTO limits VALUES (?,?,1) ON CONFLICT(key,window) DO UPDATE SET n=n+1", (key, window))
        return True


def issue_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()
