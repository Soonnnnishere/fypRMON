from fastapi.testclient import TestClient
from app.main import create_app


def _client(tmp_path):
    app = create_app(start_poller=False, db_path=str(tmp_path / "t.db"))
    return app, TestClient(app)


def test_health(tmp_path):
    _, client = _client(tmp_path)
    assert client.get("/health").json() == {"status": "ok"}


def test_devices_lists_config_devices(tmp_path):
    _, client = _client(tmp_path)
    devices = client.get("/devices").json()
    ids = {d["device_id"] for d in devices}
    assert "SW-01" in ids                    # from default app/devices.yaml
    assert devices[0]["status"] in ("ONLINE", "OFFLINE")


def test_telemetry_404_before_poll(tmp_path):
    _, client = _client(tmp_path)
    assert client.get("/telemetry/SW-01").status_code == 404


def test_alerts_and_ack(tmp_path):
    app, client = _client(tmp_path)
    app.state.db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:32:00Z")
    alerts = client.get("/alerts").json()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["timestamp"] == "2026-08-18T05:32:00Z"    # mapped from updated_at
    assert a["acknowledgment_status"] == "Unacknowledged"
    r = client.post(f"/alerts/{a['alert_id']}/ack")
    assert r.status_code == 200
    assert r.json()["acknowledgment_status"] == "Acknowledged by SuperAdmin"


def test_ack_unknown_404(tmp_path):
    _, client = _client(tmp_path)
    assert client.post("/alerts/nope/ack").status_code == 404


def test_history_shape(tmp_path):
    _, client = _client(tmp_path)
    body = client.get("/telemetry/SW-01/history?window=10").json()
    assert body["device_id"] == "SW-01"
    assert body["window"] == 10
    assert isinstance(body["samples"], list)
