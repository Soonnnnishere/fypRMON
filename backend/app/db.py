import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

_ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _shift_iso(now: str, *, hours: float) -> str:
    """Parse an iso_utc-style '...Z' timestamp, shift by `hours`, reformat the same way."""
    dt = datetime.fromisoformat(now.replace("Z", "+00:00"))
    shifted = dt - timedelta(hours=hours)
    return shifted.strftime(_ISO_FMT)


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
                updated_at TEXT NOT NULL,
                notified INTEGER NOT NULL DEFAULT 0
            );
            -- Phase-2 stub: RBAC users live here (JWT auth added later)
            CREATE TABLE IF NOT EXISTS system_users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT,
                role TEXT NOT NULL DEFAULT 'viewer',
                password TEXT  -- DEMO ONLY: plaintext for viva reference; remove for production
            );
            CREATE TABLE IF NOT EXISTS device_tokens (
                token TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            );
            """
        )
        self.conn.commit()
        # migration: add alerts.notified if an older DB predates it
        try:
            self.conn.execute("ALTER TABLE alerts ADD COLUMN notified INTEGER NOT NULL DEFAULT 0")
            self.conn.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
        # migration: add system_users.password (DEMO plaintext) to pre-existing DBs
        try:
            self.conn.execute("ALTER TABLE system_users ADD COLUMN password TEXT")
            self.conn.commit()
        except sqlite3.OperationalError:
            pass  # column already exists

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
        cutoff = _shift_iso(now, hours=hours)
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM alerts WHERE status='OPEN' AND updated_at >= ?"
                " ORDER BY updated_at DESC", (cutoff,)).fetchall()
            return [dict(r) for r in rows]

    # condition_key suffixes that only alerting.evaluate_conditions can emit from SNMP
    # data (ifOperStatus / octet counters). Must stay in sync with app.alerting.
    _SNMP_DERIVED_SUFFIXES = (":iface-down", ":congestion", ":spike")

    def resolve_stale_alerts(self, device_id: str, active_condition_keys, now: str,
                             *, resolve_snmp_conditions: bool = True) -> int:
        """Close any OPEN alert for this device whose condition no longer fires.

        If `active_condition_keys` is empty, the device is fully healthy: resolve
        ALL of its OPEN alerts (avoid emitting an invalid `NOT IN ()`).

        `resolve_snmp_conditions=False` means SNMP data was unavailable this tick, so
        we cannot observe whether SNMP-derived conditions (iface-down/congestion/spike)
        are still active -- leave those OPEN rather than resolving them. ICMP-derived
        conditions (offline/packet-loss) remain eligible for resolution either way.
        """
        active_condition_keys = list(active_condition_keys)
        snmp_guard = ""
        if not resolve_snmp_conditions:
            snmp_guard = " AND " + " AND ".join(
                "condition_key NOT LIKE ?" for _ in self._SNMP_DERIVED_SUFFIXES)
        snmp_guard_params = tuple("%" + suffix for suffix in self._SNMP_DERIVED_SUFFIXES) \
            if not resolve_snmp_conditions else ()
        with self._lock:
            if active_condition_keys:
                placeholders = ",".join("?" for _ in active_condition_keys)
                cur = self.conn.execute(
                    f"UPDATE alerts SET status='RESOLVED', updated_at=?"
                    f" WHERE device_id=? AND status='OPEN'"
                    f" AND condition_key NOT IN ({placeholders})"
                    f"{snmp_guard}",
                    (now, device_id, *active_condition_keys, *snmp_guard_params))
            else:
                cur = self.conn.execute(
                    f"UPDATE alerts SET status='RESOLVED', updated_at=?"
                    f" WHERE device_id=? AND status='OPEN'"
                    f"{snmp_guard}",
                    (now, device_id, *snmp_guard_params))
            self.conn.commit()
            return cur.rowcount

    def prune_resolved_alerts(self, now: str, retain_hours: int = 24) -> int:
        cutoff = _shift_iso(now, hours=retain_hours)
        with self._lock:
            cur = self.conn.execute(
                "DELETE FROM alerts WHERE status='RESOLVED' AND updated_at < ?",
                (cutoff,))
            self.conn.commit()
            return cur.rowcount

    def get_user(self, username: str):
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM system_users WHERE username=?", (username,)).fetchone()
            return dict(row) if row else None

    def create_user(self, *, username: str, password_hash: str, role: str,
                    password: str | None = None) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO system_users(user_id,username,password_hash,role,password)"
                " VALUES(?,?,?,?,?)",
                (f"USR-{username}", username, password_hash, role, password))
            self.conn.commit()

    def seed_default_users(self, hasher) -> None:
        with self._lock:
            count = self.conn.execute("SELECT COUNT(*) FROM system_users").fetchone()[0]
        if count:
            return
        self.create_user(username="admin", password_hash=hasher("admin123"), role="admin",
                         password="admin123")
        self.create_user(username="viewer", password_hash=hasher("viewer123"), role="viewer",
                         password="viewer123")

    def add_device_token(self, token: str, now: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO device_tokens(token,created_at) VALUES(?,?)",
                (token, now))
            self.conn.commit()

    def list_device_tokens(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self.conn.execute(
                "SELECT token FROM device_tokens").fetchall()]

    def unnotified_critical_alerts(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM alerts WHERE severity_level='CRITICAL'"
                " AND status='OPEN' AND notified=0").fetchall()
            return [dict(r) for r in rows]

    def mark_notified(self, alert_id: str) -> None:
        with self._lock:
            self.conn.execute("UPDATE alerts SET notified=1 WHERE alert_id=?", (alert_id,))
            self.conn.commit()
