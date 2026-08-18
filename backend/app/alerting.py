"""Pure alert-rule engine: maps a device's current readings to alert dicts.

Each returned dict has: condition_key, fault_title, fault_description,
severity_level. condition_key is stable per (device, condition) so the
DB layer can dedup open alerts. No side effects, no I/O.
"""

SPIKE_THRESHOLD_PCT = 50.0   # % above rolling average to flag a spike
SPIKE_MIN_BASELINE = 1.0     # Mbps floor to avoid noise on tiny traffic
PACKET_LOSS_WARN_PCT = 20.0  # reachable but lossy


def evaluate_conditions(*, device_id, reachable, oper_status, mbps,
                        rolling_avg, packet_loss):
    alerts = []
    if not reachable:
        alerts.append({
            "condition_key": f"{device_id}:offline",
            "fault_title": "Device Offline",
            "fault_description": f"{device_id} ICMP heartbeat timeout. Host unreachable.",
            "severity_level": "CRITICAL",
        })
    else:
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
    return alerts
