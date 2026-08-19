# SNMPv3 authPriv + Real-Device Config — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** Move the backend from SNMPv2c/flat config to SNMPv3 authPriv with a nested real-device config, and add congestion alerts + consecutive-ICMP-failure offline debounce.

**Architecture:** New `config.py` dataclasses (SNMPConfig/Interface/Device/Settings/Config) parse the nested YAML. `snmp.py` uses pysnmp `UsmUserData` (SHA auth + AES priv). `state.py` counts consecutive ICMP failures; `poller.py` marks OFFLINE only past the threshold and asks `alerting.py` for a congestion WARNING (per-direction util vs interface capacity). `main.py` maps `ip_address`→the API's `ip` field and drives the poll from `settings`.

**Tech Stack:** Python FastAPI, pysnmp 6.2 (v3 UsmUserData), stdlib, pytest. Backend venv: uv-managed CPython 3.12 (`cd backend && ./.venv/bin/pytest`).

**Global constraints:**
- SNMPv3 authPriv: user `rmon_admin`, auth `SHA`, priv `AES`. Map SHA→usmHMACSHAAuthProtocol, MD5→usmHMACMD5AuthProtocol, AES→usmAesCfb128Protocol, DES→usmDESPrivProtocol.
- Primary interface only: poll `device.interfaces[0]`.
- iOS/API contract UNCHANGED: `/devices` still returns field `ip` (mapped from `ip_address`); telemetry keys unchanged; congestion is an ALERT, not a telemetry field.
- Congestion util = `max(rx_mbps, tx_mbps) / capacity_mbps * 100` (per-direction, full-duplex-correct).
- OFFLINE + "Device Offline" alert only when consecutive ICMP failures ≥ `icmp_failure_threshold`.
- `devices.yaml` is GIT-IGNORED (real creds); `devices.example.yaml` is committed with placeholder IPs.
- Full suite MUST end green (0 failed; the 1 pre-existing SNMP skip stays).

---

## Task 1: Config schema (`config.py`) + devices files + gitignore (TDD)

**Files:** rewrite `backend/app/config.py`; create `backend/app/devices.example.yaml`, `backend/app/devices.yaml`; modify `.gitignore`; Test `backend/tests/test_config.py`.

**Step 1: Failing test** (`backend/tests/test_config.py` — REPLACE the old one):
```python
from app.config import load_config

YAML = """
devices:
  - device_id: "RT-01"
    name: "Virtual Core Router"
    ip_address: "10.0.0.1"
    device_type: "router"
    location: "AWS us-east-1"
    icon: "router"
    snmp:
      version: "3"
      username: "rmon_admin"
      auth_protocol: "SHA"
      auth_password: "fyp12345"
      priv_protocol: "AES"
      priv_password: "fyp12345"
      security_level: "authPriv"
      port: 161
    interfaces:
      - port_identifier: "eth0"
        if_index: 2
        max_capacity_mbps: 1000.0
settings:
  polling_interval_seconds: 1.0
  icmp_timeout_seconds: 2.0
  icmp_failure_threshold: 3
  congestion_threshold_percent: 85.0
"""

def test_load_config_snmpv3(tmp_path):
    p = tmp_path / "d.yaml"; p.write_text(YAML)
    cfg = load_config(p)
    assert cfg.settings.polling_interval_seconds == 1.0
    assert cfg.settings.icmp_failure_threshold == 3
    assert cfg.settings.congestion_threshold_percent == 85.0
    d = cfg.devices[0]
    assert d.device_id == "RT-01" and d.ip_address == "10.0.0.1" and d.device_type == "router"
    assert d.snmp.username == "rmon_admin" and d.snmp.auth_protocol == "SHA"
    assert d.snmp.priv_protocol == "AES" and d.snmp.security_level == "authPriv" and d.snmp.port == 161
    i = d.primary_interface
    assert i.port_identifier == "eth0" and i.if_index == 2 and i.max_capacity_mbps == 1000.0

def test_settings_defaults(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text('devices: []\n')  # no settings block -> defaults
    cfg = load_config(p)
    assert cfg.settings.polling_interval_seconds == 1.0 and cfg.settings.icmp_failure_threshold == 3
```

**Step 2: Run** `./.venv/bin/pytest tests/test_config.py -v` → FAIL.

**Step 3: Implement** `backend/app/config.py`:
```python
from dataclasses import dataclass
from pathlib import Path
import yaml


@dataclass
class SNMPConfig:
    version: str
    username: str
    auth_protocol: str
    auth_password: str
    priv_protocol: str
    priv_password: str
    security_level: str
    port: int = 161


@dataclass
class Interface:
    port_identifier: str
    if_index: int
    max_capacity_mbps: float


@dataclass
class Device:
    device_id: str
    name: str
    ip_address: str
    device_type: str
    location: str
    icon: str
    snmp: SNMPConfig
    interfaces: list

    @property
    def primary_interface(self) -> Interface:
        return self.interfaces[0]


@dataclass
class Settings:
    polling_interval_seconds: float = 1.0
    icmp_timeout_seconds: float = 2.0
    icmp_failure_threshold: int = 3
    congestion_threshold_percent: float = 85.0


@dataclass
class Config:
    settings: Settings
    devices: list


def load_config(path) -> Config:
    data = yaml.safe_load(Path(path).read_text()) or {}
    devices = []
    for d in (data.get("devices") or []):
        snmp = SNMPConfig(**d["snmp"])
        interfaces = [Interface(**i) for i in d["interfaces"]]
        devices.append(Device(
            device_id=d["device_id"], name=d["name"], ip_address=d["ip_address"],
            device_type=d["device_type"], location=d["location"], icon=d["icon"],
            snmp=snmp, interfaces=interfaces))
    settings = Settings(**(data.get("settings") or {}))
    return Config(settings=settings, devices=devices)
```

**Step 4: Run** → PASS.

**Step 5:** Create `backend/app/devices.example.yaml` (committed template — use the user's exact structure with placeholder IPs `YOUR_ROUTER_EC2_PUBLIC_IP` / `YOUR_SWITCH_EC2_PUBLIC_IP`, both devices RT-01 + SW-01, `settings` block). Copy it to `backend/app/devices.yaml` (this one is git-ignored; keep placeholder IPs — the user edits with real IPs).

**Step 6:** `.gitignore` — add:
```
# Real device inventory (contains SNMP creds) — keep the example template
backend/app/devices.yaml
```
Verify: `git check-ignore backend/app/devices.yaml` prints the path; `git check-ignore backend/app/devices.example.yaml` prints nothing (tracked).

**Step 7: Commit** `git add -A && git commit -m "feat: snmpv3 nested config schema + gitignored devices.yaml"`

---

## Task 2: SNMPv3 authPriv poller (`snmp.py`, TDD)

**Files:** rewrite `backend/app/monitors/snmp.py`; Test `backend/tests/test_snmp.py` (replace).

**Step 1: Failing tests:**
```python
import os, pytest
from types import SimpleNamespace
from app.monitors import snmp as snmpmod
from app.monitors.snmp import build_user_data, poll_interface
from pysnmp.hlapi.asyncio import usmHMACSHAAuthProtocol, usmAesCfb128Protocol

def _cfg():
    return SimpleNamespace(version="3", username="rmon_admin",
        auth_protocol="SHA", auth_password="fyp12345",
        priv_protocol="AES", priv_password="fyp12345",
        security_level="authPriv", port=161)

def test_build_user_data_maps_sha_aes():
    u = build_user_data(_cfg())
    assert u.authProtocol == usmHMACSHAAuthProtocol
    assert u.privProtocol == usmAesCfb128Protocol

def test_build_user_data_unknown_protocol_raises():
    c = _cfg(); c.auth_protocol = "NOPE"
    with pytest.raises(KeyError):
        build_user_data(c)

def test_poll_interface_maps_fields(monkeypatch):
    async def fake_getcmd(engine, user, target, ctx, objtype):
        return (None, None, 0, [(objtype, 1)])   # every OID -> 1 -> oper_status "up"
    monkeypatch.setattr(snmpmod, "getCmd", fake_getcmd)
    r = poll_interface("h", snmp=_cfg(), if_index=2, port=161)
    for k in ("in_octets","out_octets","in_pkts","out_pkts","oper_status"):
        assert k in r
    assert r["oper_status"] == "up"

HOST = os.environ.get("SNMP_TEST_HOST")
@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_live_v3():
    r = poll_interface(HOST, snmp=_cfg(), if_index=2)
    assert r["oper_status"] in ("up","down")
```

**Step 2: Run** → FAIL.

**Step 3: Implement** `backend/app/monitors/snmp.py`:
```python
import asyncio

from pysnmp.hlapi.asyncio import (
    getCmd, SnmpEngine, UsmUserData, UdpTransportTarget, ContextData,
    ObjectType, ObjectIdentity,
    usmHMACSHAAuthProtocol, usmHMACMD5AuthProtocol,
    usmAesCfb128Protocol, usmDESPrivProtocol,
)

_AUTH = {"SHA": usmHMACSHAAuthProtocol, "MD5": usmHMACMD5AuthProtocol}
_PRIV = {"AES": usmAesCfb128Protocol, "DES": usmDESPrivProtocol}

_OIDS = {
    "in_octets": "1.3.6.1.2.1.2.2.1.10",
    "out_octets": "1.3.6.1.2.1.2.2.1.16",
    "in_pkts": "1.3.6.1.2.1.2.2.1.11",
    "out_pkts": "1.3.6.1.2.1.2.2.1.17",
    "oper_status": "1.3.6.1.2.1.2.2.1.8",
}


def build_user_data(snmp):
    """SNMPv3 authPriv credentials from an SNMPConfig-like object."""
    return UsmUserData(
        snmp.username, snmp.auth_password, snmp.priv_password,
        authProtocol=_AUTH[snmp.auth_protocol],
        privProtocol=_PRIV[snmp.priv_protocol],
    )


async def _get(host, port, user_data, if_index):
    out = {}
    for key, base in _OIDS.items():
        errI, errS, errIdx, binds = await getCmd(
            SnmpEngine(), user_data,
            UdpTransportTarget((host, port)), ContextData(),
            ObjectType(ObjectIdentity(f"{base}.{if_index}")))
        if errI or errS:
            raise RuntimeError(f"SNMP error: {errI or errS}")
        out[key] = int(binds[0][1])
    out["oper_status"] = "up" if out["oper_status"] == 1 else "down"
    return out


def poll_interface(host, *, snmp, if_index, port=161) -> dict:
    return asyncio.run(_get(host, port, build_user_data(snmp), if_index))
```
(If `u.authProtocol`/`u.privProtocol` attribute access differs in the installed pysnmp, adjust the test to assert via the accessor the version actually exposes — but keep the mapping dict. Verify against installed pysnmp.)

**Step 4: Run** → PASS/skip. **Step 5: Commit** `feat: snmpv3 authPriv poll_interface`

---

## Task 3: Consecutive-failure counter (`state.py`, TDD)

**Files:** modify `backend/app/state.py`; Test add to `backend/tests/test_state.py`.

**Step 1: Failing test:**
```python
from app.state import StateStore

def test_note_reachability_counts_consecutive_failures():
    s = StateStore()
    assert s.note_reachability("d", reachable=False) == 1
    assert s.note_reachability("d", reachable=False) == 2
    assert s.note_reachability("d", reachable=True) == 0
    assert s.note_reachability("d", reachable=False) == 1
```

**Step 2: Run** → FAIL.

**Step 3: Implement** — add `fail_streak` to `_DeviceState.__slots__` and init to `0`; add to `StateStore`:
```python
    def note_reachability(self, device_id, reachable) -> int:
        with self._lock:
            st = self._dev(device_id)
            st.fail_streak = 0 if reachable else st.fail_streak + 1
            return st.fail_streak
```
(Add `"fail_streak"` to `_DeviceState.__slots__` and `self.fail_streak = 0` in its `__init__`.)

**Step 4: Run** → PASS. **Step 5: Commit** `feat: per-device consecutive-failure counter`

---

## Task 4: Alerting — offline param + congestion (`alerting.py`, TDD)

**Files:** modify `backend/app/alerting.py`; Test update `backend/tests/test_alerting.py`.

**Step 1: Update tests** (`test_alerting.py` — the existing tests pass `reachable=`; change to `offline=`, add congestion):
```python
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
```

**Step 2: Run** → FAIL.

**Step 3: Implement** `backend/app/alerting.py`:
```python
"""Pure alert-rule engine. No side effects/IO. Returns list of alert dicts."""

SPIKE_THRESHOLD_PCT = 50.0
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
```

**Step 4: Run** → PASS. **Step 5: Commit** `feat: offline-debounce param + congestion alert rule`

---

## Task 5: Poller rewrite (`poller.py`, TDD)

**Files:** rewrite `backend/app/poller.py`; Test rewrite `backend/tests/test_poller.py`.

**Step 1: Failing tests** — build a v3 Device + Settings; inject fakes:
```python
from types import SimpleNamespace
from app.poller import tick
from app.state import StateStore
from app.db import Database
from app.config import Device, SNMPConfig, Interface, Settings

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
    assert any(a["severity_level"] == "CRITICAL" for a in db.list_alerts(hours=48, now="x"))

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
    assert any("Congestion" in a["fault_title"] for a in db.list_alerts(hours=48, now="x"))
```

**Step 2: Run** → FAIL.

**Step 3: Implement** `backend/app/poller.py`:
```python
from app.monitors.icmp import ping_host
from app.monitors.snmp import poll_interface
from app.metrics import octets_to_mbps, humanize_count, spike_subtext
from app.alerting import evaluate_conditions
from app.timeutil import iso_utc


def tick(device, state, db, now, settings, *, ping=ping_host, snmp_poll=poll_interface):
    iface = device.primary_interface
    reach = ping(device.ip_address, count=2, timeout=settings.icmp_timeout_seconds)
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

    for a in evaluate_conditions(device_id=device.device_id, offline=offline,
            oper_status=oper_status, mbps=total_mbps, rolling_avg=rolling_avg,
            packet_loss=packet_loss, rx_mbps=rx_mbps, tx_mbps=tx_mbps,
            capacity_mbps=iface.max_capacity_mbps,
            congestion_threshold_pct=settings.congestion_threshold_percent):
        db.upsert_alert(device_id=device.device_id, condition_key=a["condition_key"],
                        fault_title=a["fault_title"], fault_description=a["fault_description"],
                        severity_level=a["severity_level"], now=telemetry["timestamp"])
    return telemetry
```

**Step 4: Run** → PASS. **Step 5: Commit** `feat: poller uses snmpv3 config, offline debounce, congestion`

---

## Task 6: main.py wiring + API test fixtures + full green (TDD/regression)

**Files:** modify `backend/app/main.py`; modify `backend/tests/test_api.py`.

**Changes to `main.py`:**
- `/devices` builder: `"ip": d.ip_address` (was `d.ip`); status from latest telemetry as before.
- Scheduler: `seconds=config.settings.polling_interval_seconds` (was `config.poll_interval_seconds`).
- `_poll_cycle(config, state, db)`: call `tick(dev, state, db, now, config.settings)`.
- `create_app` default config path: prefer `Path(__file__).parent/"devices.yaml"`, else fall back to `.../devices.example.yaml` (so a fresh clone without the git-ignored file still boots).

**`test_api.py`:** the seeded-config tests must match the new example (RT-01 + SW-01). Update `test_devices_lists_config_devices` to assert `{"RT-01","SW-01"} <= ids` and that each item still has an `ip` + `status` field. `test_telemetry_404_before_poll` can keep using `RT-01` (present). Keep all auth headers (Phase-2). No new endpoints.

**Step 1–4:** Run `./.venv/bin/pytest -q` → fix until the FULL suite is green (0 failed, 1 SNMP skip). Pay attention: any other test constructing a `Device(...)` with old kwargs must be updated to the new schema.
**Step 5: Commit** `feat: main.py drives poll from settings + ip_address; fix api fixtures`

---

## Task 7: README + verify

**Files:** modify `README.md`.
- Document the new `devices.yaml` schema (SNMPv3 authPriv), that it's git-ignored (copy `devices.example.yaml` → `devices.yaml` and fill real EC2 IPs), and the new alert behaviors (congestion at 85% of capacity, offline after 3 consecutive ICMP failures).
- Note the demo creds `fyp12345` are not production-grade.
- **Commit** `docs: document snmpv3 device config + new alert behaviors`

---

## Notes for the executor
- **TDD:** Tasks 1–5 strict red→green→commit. Task 6 is regression-to-green. Every task runs the FULL suite before its commit — nothing may leave the suite red.
- **iOS untouched:** do NOT modify anything under `ios/`. The `/devices` response keeps its `ip` field name.
- **Secrets:** never commit `devices.yaml`; verify with `git check-ignore`.
- **pysnmp v3:** the auth/priv protocol constants are verified importable; if `UsmUserData` attribute access differs, adapt the test assertion to the installed accessor but keep the `_AUTH`/`_PRIV` mapping.
