import sqlite3
import threading
from pathlib import Path
from typing import Optional


class Database:
    def __init__(self, path: str | Path):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()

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

    def upsert_alert(self, *, device_id, condition_key, fault_title,
                     fault_description, severity_level, now) -> str:
        with self._lock:
            cur = self.conn.execute(
                "SELECT alert_id FROM alerts WHERE condition_key=? AND status='OPEN'",
                (condition_key,))
            row = cur.fetchone()
            if row:
                self.conn.execute("UPDATE alerts SET updated_at=? WHERE alert_id=?",
                                  (now, row["alert_id"]))
                self.conn.commit()
                return row["alert_id"]
            alert_id = "ALT-" + condition_key[:24].replace(":", "-") + "-" + now.replace(":", "")[-6:]
            self.conn.execute(
                """INSERT INTO alerts(alert_id,device_id,fault_title,fault_description,
                   severity_level,condition_key,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (alert_id, device_id, fault_title, fault_description,
                 severity_level, condition_key, now, now))
            self.conn.commit()
            return alert_id

    def acknowledge(self, alert_id: str, by: str) -> Optional[dict]:
        with self._lock:
            self.conn.execute(
                "UPDATE alerts SET acknowledgment_status=? WHERE alert_id=?",
                (f"Acknowledged by {by}", alert_id))
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM alerts WHERE alert_id=?", (alert_id,)).fetchone()
            return dict(row) if row is not None else None

    def list_alerts(self, hours: int, now: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM alerts ORDER BY updated_at DESC").fetchall()
            return [dict(r) for r in rows]  # hours-window filtering added later with real timestamps
