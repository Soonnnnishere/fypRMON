from app.poller import tick
from app.state import StateStore
from app.db import Database
from app.config import Device


DEV = Device(device_id="SW-01", name="R1", ip="127.0.0.1", location="L",
             icon="router", snmp_community="public", if_index=1)


def _fake_ping_up(ip, count=3, timeout=1):
    return {"reachable": True, "rtt_ms": 1.0, "packet_loss": 0.0}


def _fake_ping_down(ip, count=3, timeout=1):
    return {"reachable": False, "rtt_ms": 0.0, "packet_loss": 100.0}


def test_tick_offline_sets_status_and_alert(tmp_path):
    state = StateStore()
    db = Database(tmp_path / "t.db"); db.init_schema()

    def snmp_fail(host, community="public", if_index=1):
        raise RuntimeError("no snmp")

    tel = tick(DEV, state, db, now=1000.0, ping=_fake_ping_down, snmp_poll=snmp_fail)
    assert tel["status"] == "OFFLINE"
    assert tel["total_mbps"] == 0.0
    alerts = db.list_alerts(hours=48, now="x")
    assert any(a["severity_level"] == "CRITICAL" for a in alerts)


def test_tick_computes_mbps_from_delta(tmp_path):
    state = StateStore()
    db = Database(tmp_path / "t.db"); db.init_schema()
    counters = {"in": 0, "out": 0}

    def snmp(host, community="public", if_index=1):
        return {"in_octets": counters["in"], "out_octets": counters["out"],
                "in_pkts": 1_420_000, "out_pkts": 890_000, "oper_status": "up"}

    # first tick: no previous counters -> 0 Mbps, primes prev
    t1 = tick(DEV, state, db, now=1000.0, ping=_fake_ping_up, snmp_poll=snmp)
    assert t1["total_mbps"] == 0.0
    assert t1["status"] == "ONLINE"
    assert t1["rx_packets"] == "1.42M"

    # advance counters by 1_000_000 in-octets over 1s -> 8 Mbps rx
    counters["in"] = 1_000_000
    t2 = tick(DEV, state, db, now=1001.0, ping=_fake_ping_up, snmp_poll=snmp)
    assert t2["rx_mbps"] == 8.0
    assert t2["total_mbps"] == 8.0
