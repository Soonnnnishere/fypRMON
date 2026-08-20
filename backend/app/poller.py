from app.monitors.icmp import ping_host
from app.monitors.snmp import poll_interface
from app.metrics import octets_to_mbps, humanize_count, spike_subtext
from app.alerting import evaluate_conditions
from app.timeutil import iso_utc


def tick(device, state, db, now, settings, *, ping=ping_host, snmp_poll=poll_interface):
    iface = device.primary_interface
    # count=1: icmplib waits a full `interval` (1s) BETWEEN pings, so count=2 cost
    # ~1s/device and a 2-device cycle overran the 1s poll schedule (cycles got
    # skipped -> irregular sampling -> telemetry blinked to 0). One ping is instant;
    # icmp_failure_threshold=3 still guards against a single dropped ping.
    reach = ping(device.ip_address, count=1, timeout=settings.icmp_timeout_seconds)
    packet_loss = reach["packet_loss"]
    fails = state.note_reachability(device.device_id, reach["reachable"])
    offline = fails >= settings.icmp_failure_threshold

    snmp = None
    try:
        snmp = snmp_poll(device.ip_address, snmp=device.snmp,
                         if_index=iface.if_index, port=device.snmp.port)
    except Exception:
        snmp = None

    rx_mbps = tx_mbps = 0.0
    oper_status = "up"
    rx_packets = tx_packets = "0"
    if snmp is not None:
        oper_status = snmp["oper_status"]
        rx_packets = humanize_count(snmp["in_pkts"])
        tx_packets = humanize_count(snmp["out_pkts"])
        prev = state.get_prev(device.device_id)
        if prev is not None:
            p_in, p_out, p_ts = prev
            secs = now - p_ts
            rx_mbps = octets_to_mbps(p_in, snmp["in_octets"], secs)
            tx_mbps = octets_to_mbps(p_out, snmp["out_octets"], secs)
        state.set_prev(device.device_id, in_octets=snmp["in_octets"],
                       out_octets=snmp["out_octets"], ts=now)

    total_mbps = round(rx_mbps + tx_mbps, 1)
    rolling_avg = state.rolling_avg(device.device_id)

    telemetry = {
        "device_id": device.device_id,
        "port_identifier": iface.port_identifier,
        "total_mbps": total_mbps, "rx_mbps": rx_mbps, "tx_mbps": tx_mbps,
        "rx_packets": rx_packets, "tx_packets": tx_packets,
        "spike": spike_subtext(total_mbps, rolling_avg),
        "status": "OFFLINE" if offline else "ONLINE",
        "timestamp": iso_utc(now),
    }
    state.record(device.device_id, telemetry=telemetry, mbps_sample=total_mbps)

    fired_keys = []
    for a in evaluate_conditions(device_id=device.device_id, offline=offline,
            oper_status=oper_status, mbps=total_mbps, rolling_avg=rolling_avg,
            packet_loss=packet_loss, rx_mbps=rx_mbps, tx_mbps=tx_mbps,
            capacity_mbps=iface.max_capacity_mbps,
            congestion_threshold_pct=settings.congestion_threshold_percent):
        db.upsert_alert(device_id=device.device_id, condition_key=a["condition_key"],
                        fault_title=a["fault_title"], fault_description=a["fault_description"],
                        severity_level=a["severity_level"], now=telemetry["timestamp"])
        fired_keys.append(a["condition_key"])
    db.resolve_stale_alerts(device.device_id, fired_keys, now=telemetry["timestamp"],
                            resolve_snmp_conditions=(snmp is not None))
    return telemetry
