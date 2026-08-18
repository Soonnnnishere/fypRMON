from app.alerting import evaluate_conditions

def test_device_offline_is_critical():
    alerts = evaluate_conditions(device_id="SW-01", reachable=False,
        oper_status="up", mbps=0.0, rolling_avg=0.0, packet_loss=100.0)
    assert any(a["severity_level"] == "CRITICAL" for a in alerts)

def test_iface_down_is_critical():
    alerts = evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="down", mbps=0.0, rolling_avg=0.0, packet_loss=0.0)
    assert any("Offline" in a["fault_title"] for a in alerts)
    assert any(a["severity_level"] == "CRITICAL" for a in alerts)

def test_spike_is_warning():
    alerts = evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="up", mbps=45.0, rolling_avg=10.0, packet_loss=0.0)
    assert any(a["severity_level"] == "WARNING" for a in alerts)

def test_healthy_no_alerts():
    assert evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="up", mbps=10.0, rolling_avg=10.0, packet_loss=0.0) == []

def test_condition_keys_are_stable_and_unique():
    alerts = evaluate_conditions(device_id="SW-01", reachable=False,
        oper_status="down", mbps=0.0, rolling_avg=0.0, packet_loss=100.0)
    keys = [a["condition_key"] for a in alerts]
    assert len(keys) == len(set(keys))
    assert all(k.startswith("SW-01:") for k in keys)
