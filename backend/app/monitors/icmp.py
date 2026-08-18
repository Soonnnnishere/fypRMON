from icmplib import ping


def ping_host(ip: str, count: int = 3, timeout: int = 1) -> dict:
    try:
        h = ping(ip, count=count, timeout=timeout, privileged=False)
        return {
            "reachable": h.is_alive,
            "rtt_ms": round(h.avg_rtt, 1),
            "packet_loss": round(h.packet_loss * 100, 1),
        }
    except Exception:
        return {"reachable": False, "rtt_ms": 0.0, "packet_loss": 100.0}
