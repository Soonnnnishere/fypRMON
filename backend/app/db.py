import sqlite3
from pathlib import Path


class Database:
    def __init__(self, path: str | Path):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                alert_id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                fault_title TEXT NOT NULL,
                fault_description TEXT NOT NULL,
                severity_level TEXT NOT NULL,
                condition_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                acknowledgment_status TEXT NOT NULL DEFAULT 'Unacknowledged',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            -- Phase-2 stub: RBAC users live here (JWT auth added later)
            CREATE TABLE IF NOT EXISTS system_users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT,
                role TEXT NOT NULL DEFAULT 'viewer'
            );
            """
        )
        self.conn.commit()
