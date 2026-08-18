from app.monitors.icmp import ping_host
from app.monitors.snmp import poll_interface
from app.metrics import octets_to_mbps, humanize_count, spike_subtext
from app.alerting import evaluate_conditions
from app.timeutil import iso_utc


def tick(device, state, db, now, *, ping=ping_host, snmp_poll=poll_interface):
    reach = ping(device.ip, count=2, timeout=1)
    reachable = reach["reachable"]
    packet_loss = reach["packet_loss"]

    snmp = None
    try:
        snmp = snmp_poll(device.ip, community=device.snmp_community,
                         if_index=device.if_index)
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
    rolling_avg = state.rolling_avg(device.device_id)   # BEFORE recording current

    telemetry = {
        "device_id": device.device_id,
        "port_identifier": f"Port {device.if_index}",
        "total_mbps": total_mbps,
        "rx_mbps": rx_mbps,
        "tx_mbps": tx_mbps,
        "rx_packets": rx_packets,
        "tx_packets": tx_packets,
        "spike": spike_subtext(total_mbps, rolling_avg),
        "status": "ONLINE" if reachable else "OFFLINE",
        "timestamp": iso_utc(now),
    }
    state.record(device.device_id, telemetry=telemetry, mbps_sample=total_mbps)

    for a in evaluate_conditions(device_id=device.device_id, reachable=reachable,
                                 oper_status=oper_status, mbps=total_mbps,
                                 rolling_avg=rolling_avg, packet_loss=packet_loss):
        db.upsert_alert(device_id=device.device_id, condition_key=a["condition_key"],
                        fault_title=a["fault_title"], fault_description=a["fault_description"],
                        severity_level=a["severity_level"], now=telemetry["timestamp"])
    return telemetry
