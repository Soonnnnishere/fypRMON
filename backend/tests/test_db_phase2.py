from app.db import Database

def _db(tmp_path):
    d = Database(tmp_path / "t.db"); d.init_schema(); return d

def test_create_and_get_user(tmp_path):
    d = _db(tmp_path)
    d.create_user(username="admin", password_hash="H", role="admin")
    u = d.get_user("admin")
    assert u["role"] == "admin" and u["password_hash"] == "H"
    assert d.get_user("nope") is None

def test_seed_default_users_only_when_empty(tmp_path):
    d = _db(tmp_path)
    d.seed_default_users(lambda pw: "hash:" + pw)
    assert d.get_user("admin")["role"] == "admin"
    assert d.get_user("viewer")["role"] == "viewer"
    # second call must not error or duplicate
    d.seed_default_users(lambda pw: "DIFFERENT")
    assert d.get_user("admin")["password_hash"] == "hash:admin123"

def test_device_tokens(tmp_path):
    d = _db(tmp_path)
    d.add_device_token("abc123", now="2026-08-19T00:00:00Z")
    d.add_device_token("abc123", now="2026-08-19T00:01:00Z")  # idempotent
    assert d.list_device_tokens() == ["abc123"]

def test_unnotified_criticals_and_mark(tmp_path):
    d = _db(tmp_path)
    aid = d.upsert_alert(device_id="SW-03", condition_key="SW-03:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    assert [a["alert_id"] for a in d.unnotified_critical_alerts()] == [aid]
    d.mark_notified(aid)
    assert d.unnotified_critical_alerts() == []
