from types import SimpleNamespace
from app.poller import tick
from app.state import StateStore
from app.db import Database
from app.config import Device, SNMPConfig, Interface, Settings
from app.timeutil import iso_utc

SNMP = SNMPConfig(version="3", username="rmon_admin", auth_protocol="SHA",
    auth_password="fyp12345", priv_protocol="AES", priv_password="fyp12345",
    security_level="authPriv", port=161)
DEV = Device(device_id="RT-01", name="R", ip_address="10.0.0.1", device_type="router",
    location="L", icon="router", snmp=SNMP,
    interfaces=[Interface(port_identifier="eth0", if_index=2, max_capacity_mbps=1000.0)])
SET = Settings(polling_interval_seconds=1.0, icmp_timeout_seconds=2.0,
    icmp_failure_threshold=3, congestion_threshold_percent=85.0)

def _up(ip, count=3, timeout=1): return {"reachable": True, "rtt_ms": 1.0, "packet_loss": 0.0}
def _down(ip, count=3, timeout=1): return {"reachable": False, "rtt_ms": 0.0, "packet_loss": 100.0}
def _snmp_fail(host, *, snmp, if_index, port=161): raise RuntimeError("no snmp")
def _snmp_iface_down(host, *, snmp, if_index, port=161):
    return {"in_octets": 0, "out_octets": 0, "in_pkts": 0, "out_pkts": 0, "oper_status": "down"}
def _snmp_iface_up(host, *, snmp, if_index, port=161):
    return {"in_octets": 0, "out_octets": 0, "in_pkts": 0, "out_pkts": 0, "oper_status": "up"}

def _iface_down_row(db):
    return db.conn.execute(
        "SELECT alert_id, status FROM alerts WHERE device_id=? AND condition_key=?",
        ("RT-01", "RT-01:iface-down")).fetchone()

def _db(tmp_path):
    d = Database(tmp_path / "t.db"); d.init_schema(); return d

def test_port_identifier_from_interface(tmp_path):
    t = tick(DEV, StateStore(), _db(tmp_path), now=1000.0, settings=SET,
             ping=_up, snmp_poll=_snmp_fail)
    assert t["port_identifier"] == "eth0"

def test_offline_debounce_threshold(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    t1 = tick(DEV, s, db, now=1000.0, settings=SET, ping=_down, snmp_poll=_snmp_fail)
    assert t1["status"] == "ONLINE"          # 1 failure < 3
    tick(DEV, s, db, now=1001.0, settings=SET, ping=_down, snmp_poll=_snmp_fail)  # 2
    t3 = tick(DEV, s, db, now=1002.0, settings=SET, ping=_down, snmp_poll=_snmp_fail)  # 3
    assert t3["status"] == "OFFLINE"
    assert any(a["severity_level"] == "CRITICAL"
               for a in db.list_alerts(hours=48, now=iso_utc(1002.0)))

def test_recovery_resets_streak(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    for n in (1000.0, 1001.0): tick(DEV, s, db, now=n, settings=SET, ping=_down, snmp_poll=_snmp_fail)
    t = tick(DEV, s, db, now=1002.0, settings=SET, ping=_up, snmp_poll=_snmp_fail)
    assert t["status"] == "ONLINE"

def test_mbps_delta_and_congestion(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    counters = {"in": 0, "out": 0}
    def snmp(host, *, snmp, if_index, port=161):
        return {"in_octets": counters["in"], "out_octets": counters["out"],
                "in_pkts": 1_420_000, "out_pkts": 890_000, "oper_status": "up"}
    tick(DEV, s, db, now=1000.0, settings=SET, ping=_up, snmp_poll=snmp)  # prime
    # 900 Mbps rx over 1s = 112_500_000 bytes; >85% of 1000 -> congestion
    counters["in"] = 112_500_000
    t = tick(DEV, s, db, now=1001.0, settings=SET, ping=_up, snmp_poll=snmp)
    assert t["rx_mbps"] == 900.0
    assert any("Congestion" in a["fault_title"]
               for a in db.list_alerts(hours=48, now=iso_utc(1001.0)))


def test_auto_recovery_resolves_stale_alert(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    # 3 consecutive ping failures -> offline alert fires and is OPEN
    for n in (1000.0, 1001.0, 1002.0):
        t = tick(DEV, s, db, now=n, settings=SET, ping=_down, snmp_poll=_snmp_fail)
    assert t["status"] == "OFFLINE"
    open_alerts = db.list_alerts(hours=48, now=iso_utc(1002.0))
    assert any(a["device_id"] == "RT-01" and a["severity_level"] == "CRITICAL"
               for a in open_alerts)

    # next tick succeeds -> offline condition clears -> stale alert auto-resolves
    tick(DEV, s, db, now=1003.0, settings=SET, ping=_up, snmp_poll=_snmp_fail)

    row = db.conn.execute(
        "SELECT status FROM alerts WHERE device_id=? AND condition_key=?",
        ("RT-01", "RT-01:offline")).fetchone()
    assert row["status"] == "RESOLVED"


def test_transient_snmp_failure_does_not_resolve_snmp_alert(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    # SNMP reachable, iface reports down -> iface-down alert fires OPEN
    tick(DEV, s, db, now=1000.0, settings=SET, ping=_up, snmp_poll=_snmp_iface_down)
    assert _iface_down_row(db)["status"] == "OPEN"

    # this cycle's SNMP poll raises (transient failure): we can't observe iface
    # state, so the alert must NOT be silently resolved
    tick(DEV, s, db, now=1001.0, settings=SET, ping=_up, snmp_poll=_snmp_fail)
    assert _iface_down_row(db)["status"] == "OPEN"


def test_snmp_present_and_condition_cleared_still_resolves(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    tick(DEV, s, db, now=1000.0, settings=SET, ping=_up, snmp_poll=_snmp_iface_down)
    assert _iface_down_row(db)["status"] == "OPEN"

    # SNMP succeeds this cycle and reports the interface back up -> real recovery
    tick(DEV, s, db, now=1001.0, settings=SET, ping=_up, snmp_poll=_snmp_iface_up)
    assert _iface_down_row(db)["status"] == "RESOLVED"


def test_no_duplicate_refire_across_snmp_fail_then_recover(tmp_path):
    s = StateStore(); db = _db(tmp_path)
    tick(DEV, s, db, now=1000.0, settings=SET, ping=_up, snmp_poll=_snmp_iface_down)
    first_id = _iface_down_row(db)["alert_id"]

    # transient SNMP failure in between -- must not resolve-then-refire
    tick(DEV, s, db, now=1001.0, settings=SET, ping=_up, snmp_poll=_snmp_fail)

    # SNMP recovers and the interface is *still* down -> same alert, same id,
    # never a second row (which would mean a duplicate push notification)
    tick(DEV, s, db, now=1002.0, settings=SET, ping=_up, snmp_poll=_snmp_iface_down)
    rows = db.conn.execute(
        "SELECT alert_id, status FROM alerts WHERE device_id=? AND condition_key=?",
        ("RT-01", "RT-01:iface-down")).fetchall()
    assert len(rows) == 1
    assert rows[0]["alert_id"] == first_id
    assert rows[0]["status"] == "OPEN"
