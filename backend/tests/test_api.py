import time

from fastapi.testclient import TestClient
from app.main import create_app
from app.timeutil import iso_utc


def _client(tmp_path):
    app = create_app(start_poller=False, db_path=str(tmp_path / "t.db"))
    return app, TestClient(app)


def _admin_headers(client):
    r = client.post("/auth/login", json={"username": "admin", "password": "admin123"})
    tok = r.json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_health(tmp_path):
    _, client = _client(tmp_path)
    assert client.get("/health").json() == {"status": "ok"}


def test_devices_lists_config_devices(tmp_path):
    _, client = _client(tmp_path)
    devices = client.get("/devices", headers=_admin_headers(client)).json()
    ids = {d["device_id"] for d in devices}
    assert {"RT-01", "SW-01"} <= ids         # from default app/devices.yaml
    for d in devices:
        assert d["ip"]
        assert d["status"] in ("ONLINE", "OFFLINE")


def test_telemetry_404_before_poll(tmp_path):
    _, client = _client(tmp_path)
    assert client.get("/telemetry/SW-01", headers=_admin_headers(client)).status_code == 404


def test_alerts_and_ack(tmp_path):
    app, client = _client(tmp_path)
    headers = _admin_headers(client)
    # fresh timestamp: a just-fired OPEN alert must fall inside the default
    # 48-hour /alerts window regardless of when this test runs
    fresh_ts = iso_utc(time.time())
    app.state.db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now=fresh_ts)
    alerts = client.get("/alerts", headers=headers).json()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["timestamp"] == fresh_ts    # mapped from updated_at
    assert a["acknowledgment_status"] == "Unacknowledged"
    r = client.post(f"/alerts/{a['alert_id']}/ack", headers=headers)
    assert r.status_code == 200
    assert r.json()["acknowledgment_status"] == "Acknowledged by admin"


def test_ack_unknown_404(tmp_path):
    _, client = _client(tmp_path)
    headers = _admin_headers(client)
    assert client.post("/alerts/nope/ack", headers=headers).status_code == 404


def test_history_shape(tmp_path):
    _, client = _client(tmp_path)
    headers = _admin_headers(client)
    body = client.get("/telemetry/SW-01/history?window=10", headers=headers).json()
    assert body["device_id"] == "SW-01"
    assert body["window"] == 10
    assert isinstance(body["samples"], list)
