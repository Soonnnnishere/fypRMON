"""Pure alert-rule engine. No side effects/IO. Returns list of alert dicts."""

from app.metrics import SPIKE_THRESHOLD_PCT

SPIKE_MIN_BASELINE = 1.0
PACKET_LOSS_WARN_PCT = 20.0


def evaluate_conditions(*, device_id, offline, oper_status, mbps, rolling_avg,
                        packet_loss, rx_mbps=0.0, tx_mbps=0.0,
                        capacity_mbps=0.0, congestion_threshold_pct=85.0):
    alerts = []
    if offline:
        alerts.append({
            "condition_key": f"{device_id}:offline",
            "fault_title": "Device Offline",
            "fault_description": f"{device_id} ICMP heartbeat timeout. Host unreachable.",
            "severity_level": "CRITICAL",
        })
        return alerts

    if oper_status == "down":
        alerts.append({
            "condition_key": f"{device_id}:iface-down",
            "fault_title": f"{device_id} Interface Offline",
            "fault_description": f"{device_id} SNMP ifOperStatus reports link down.",
            "severity_level": "CRITICAL",
        })
    if packet_loss >= PACKET_LOSS_WARN_PCT:
        alerts.append({
            "condition_key": f"{device_id}:packet-loss",
            "fault_title": "High Packet Loss",
            "fault_description": f"{device_id} packet loss at {packet_loss:.0f}%.",
            "severity_level": "WARNING",
        })
    if (rolling_avg >= SPIKE_MIN_BASELINE
            and (mbps - rolling_avg) / rolling_avg * 100 >= SPIKE_THRESHOLD_PCT):
        alerts.append({
            "condition_key": f"{device_id}:spike",
            "fault_title": "Traffic Spike",
            "fault_description": f"{device_id} throughput {mbps:.1f} Mbps exceeds baseline.",
            "severity_level": "WARNING",
        })
    if capacity_mbps > 0:
        util = max(rx_mbps, tx_mbps) / capacity_mbps * 100
        if util >= congestion_threshold_pct:
            alerts.append({
                "condition_key": f"{device_id}:congestion",
                "fault_title": "Congestion",
                "fault_description": f"{device_id} link utilization {util:.0f}% of capacity.",
                "severity_level": "WARNING",
            })
    return alerts
