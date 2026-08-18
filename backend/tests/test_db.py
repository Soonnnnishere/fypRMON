from app.db import Database


def test_init_creates_tables(tmp_path):
    db = Database(tmp_path / "t.db")
    db.init_schema()
    names = {r[0] for r in db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "alerts" in names
    assert "system_users" in names  # Phase-2 stub, created now


def test_upsert_dedups_by_condition(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    id1 = db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:32:00Z")
    id2 = db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:33:00Z")
    assert id1 == id2                          # same id returned on dedup
    rows = db.list_alerts(hours=48, now="2026-08-18T06:00:00Z")
    assert len(rows) == 1                      # deduped
    assert rows[0]["updated_at"] == "2026-08-18T05:33:00Z"  # refreshed


def test_acknowledge(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    aid = db.upsert_alert(device_id="SW-01", condition_key="k",
        fault_title="x", fault_description="y", severity_level="WARNING",
        now="2026-08-18T05:32:00Z")
    updated = db.acknowledge(aid, by="SuperAdmin")
    assert updated["acknowledgment_status"] == "Acknowledged by SuperAdmin"


def test_acknowledge_unknown_returns_none(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    assert db.acknowledge("nope", by="X") is None
