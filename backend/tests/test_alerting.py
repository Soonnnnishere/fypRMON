from app.alerting import evaluate_conditions

def test_device_offline_is_critical():
    a = evaluate_conditions(device_id="SW-01", offline=True, oper_status="up",
        mbps=0, rolling_avg=0, packet_loss=100, rx_mbps=0, tx_mbps=0,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert any(x["severity_level"] == "CRITICAL" for x in a)

def test_not_offline_below_threshold_no_offline_alert():
    a = evaluate_conditions(device_id="SW-01", offline=False, oper_status="up",
        mbps=0, rolling_avg=0, packet_loss=100, rx_mbps=0, tx_mbps=0,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert not any("Offline" in x["fault_title"] and x["severity_level"]=="CRITICAL"
                   and x["condition_key"].endswith(":offline") for x in a)

def test_iface_down_is_critical():
    a = evaluate_conditions(device_id="SW-01", offline=False, oper_status="down",
        mbps=0, rolling_avg=0, packet_loss=0, rx_mbps=0, tx_mbps=0,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert any("Offline" in x["fault_title"] and x["severity_level"]=="CRITICAL" for x in a)

def test_spike_is_warning():
    a = evaluate_conditions(device_id="SW-01", offline=False, oper_status="up",
        mbps=45, rolling_avg=10, packet_loss=0, rx_mbps=25, tx_mbps=20,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert any(x["severity_level"]=="WARNING" for x in a)

def test_congestion_warning():
    a = evaluate_conditions(device_id="SW-01", offline=False, oper_status="up",
        mbps=1000, rolling_avg=1000, packet_loss=0, rx_mbps=900, tx_mbps=100,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert any("Congestion" in x["fault_title"] and x["severity_level"]=="WARNING" for x in a)

def test_no_congestion_below_threshold():
    a = evaluate_conditions(device_id="SW-01", offline=False, oper_status="up",
        mbps=600, rolling_avg=600, packet_loss=0, rx_mbps=500, tx_mbps=100,
        capacity_mbps=1000, congestion_threshold_pct=85)
    assert not any("Congestion" in x["fault_title"] for x in a)

def test_healthy_no_alerts():
    assert evaluate_conditions(device_id="SW-01", offline=False, oper_status="up",
        mbps=10, rolling_avg=10, packet_loss=0, rx_mbps=6, tx_mbps=4,
        capacity_mbps=1000, congestion_threshold_pct=85) == []
