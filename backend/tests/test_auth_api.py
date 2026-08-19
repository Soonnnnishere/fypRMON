from fastapi.testclient import TestClient
from app.main import create_app

def _client(tmp_path):
    app = create_app(start_poller=False, db_path=str(tmp_path / "t.db"))
    return app, TestClient(app)

def _login(client, u, p):
    return client.post("/auth/login", json={"username": u, "password": p})

def test_login_success_and_me(tmp_path):
    _, c = _client(tmp_path)
    r = _login(c, "admin", "admin123")
    assert r.status_code == 200
    tok = r.json()["access_token"]; assert r.json()["role"] == "admin"
    me = c.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.json()["username"] == "admin"

def test_login_bad_credentials(tmp_path):
    _, c = _client(tmp_path)
    assert _login(c, "admin", "wrong").status_code == 401

def test_devices_requires_auth(tmp_path):
    _, c = _client(tmp_path)
    assert c.get("/devices").status_code == 401
    tok = _login(c, "viewer", "viewer123").json()["access_token"]
    assert c.get("/devices", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

def test_health_is_public(tmp_path):
    _, c = _client(tmp_path)
    assert c.get("/health").status_code == 200

def test_rbac_viewer_cannot_ack_admin_can(tmp_path):
    app, c = _client(tmp_path)
    app.state.db.upsert_alert(device_id="SW-01", condition_key="k",
        fault_title="t", fault_description="d", severity_level="CRITICAL",
        now="2026-08-19T00:00:00Z")
    aid = app.state.db.list_alerts(hours=48, now="2026-08-19T00:05:00Z")[0]["alert_id"]
    vtok = _login(c, "viewer", "viewer123").json()["access_token"]
    assert c.post(f"/alerts/{aid}/ack", headers={"Authorization": f"Bearer {vtok}"}).status_code == 403
    atok = _login(c, "admin", "admin123").json()["access_token"]
    r = c.post(f"/alerts/{aid}/ack", headers={"Authorization": f"Bearer {atok}"})
    assert r.status_code == 200
    assert r.json()["acknowledgment_status"] == "Acknowledged by admin"
