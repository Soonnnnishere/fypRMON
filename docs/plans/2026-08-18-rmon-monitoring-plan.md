# RMON Monitoring Dashboard — Phase 1 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a working Phase-1 demo — a Python FastAPI backend that does real ICMP + SNMP/RMON monitoring of hosts and serves JSON, plus a dark glassmorphic SwiftUI iOS dashboard (Assets / Telemetry / Alerts) that runs in the Xcode Simulator.

**Architecture:** In-process background poller probes each device (ICMP ping + SNMP octet counters) on a fixed interval, computes throughput from counter deltas, holds latest + rolling history in memory, and writes deduped alert events to SQLite. FastAPI endpoints only read that state so the iPhone's 1s polling never blocks. SwiftUI app (MVVM) polls the API with URLSession async/await and renders live Swift Charts.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, pysnmp, icmplib, apscheduler, PyYAML, pytest, sqlite3 · SwiftUI iOS 16+, Swift Charts.

**Phase-2 seams to preserve (do not remove):** `notifier.py` push hook, `auth.py` pass-through middleware, `system_users` table stub, iOS `NotificationService` protocol. See design doc §2.

---

## Milestone 0 — Backend scaffold

### Task 0.1: Python environment & deps

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/pytest.ini`

**Step 1:** Write `backend/requirements.txt`:
```
fastapi==0.115.*
uvicorn[standard]==0.30.*
pysnmp==6.2.*
icmplib==3.0.*
apscheduler==3.10.*
PyYAML==6.*
pytest==8.*
httpx==0.27.*
```

**Step 2:** Write `backend/pytest.ini`:
```ini
[pytest]
testpaths = tests
pythonpath = .
```

**Step 3:** Create venv & install with `uv` (this machine's Homebrew Python 3.12 has a broken `ensurepip`/pip — `uv` sidesteps it):
```bash
cd backend
/opt/homebrew/bin/uv venv .venv --python /opt/homebrew/bin/python3.12
/opt/homebrew/bin/uv pip install --python .venv/bin/python -r requirements.txt
```
Expected: installs without error.

**Step 4: Commit**
```bash
git add backend/requirements.txt backend/pytest.ini && git commit -m "chore: backend python scaffold"
```

---

## Milestone 1 — Telemetry math (pure functions, TDD)

Pure functions first — no network needed, fully unit-testable.

### Task 1.1: Octet-delta → Mbps

**Files:**
- Create: `backend/app/metrics.py`
- Test: `backend/tests/test_metrics.py`

**Step 1: Write failing test** in `backend/tests/test_metrics.py`:
```python
from app.metrics import octets_to_mbps

def test_octets_to_mbps_basic():
    # 1_000_000 bytes over 1s = 8_000_000 bits = 8 Mbps
    assert octets_to_mbps(prev=0, curr=1_000_000, seconds=1.0) == 8.0

def test_octets_to_mbps_handles_counter_wrap():
    # curr < prev → counter reset; treat as 0, don't return negative
    assert octets_to_mbps(prev=5_000_000, curr=10_000, seconds=1.0) == 0.0

def test_octets_to_mbps_zero_interval():
    assert octets_to_mbps(prev=0, curr=1_000_000, seconds=0.0) == 0.0
```

**Step 2: Run** `./.venv/bin/pytest tests/test_metrics.py -v` → FAIL (no module).

**Step 3: Implement** `backend/app/metrics.py`:
```python
def octets_to_mbps(prev: int, curr: int, seconds: float) -> float:
    """Convert a byte-counter delta into Mbps. Guards counter wrap & zero interval."""
    if seconds <= 0 or curr < prev:
        return 0.0
    bits = (curr - prev) * 8
    return round(bits / seconds / 1_000_000, 1)
```

**Step 4: Run** the test → PASS.

**Step 5: Commit** `git add -A && git commit -m "feat: octet-delta to Mbps conversion"`

### Task 1.2: Packet humanizer

**Files:** `backend/app/metrics.py` (modify), `backend/tests/test_metrics.py` (modify)

**Step 1: Add failing tests:**
```python
from app.metrics import humanize_count

def test_humanize_millions():
    assert humanize_count(1_420_000) == "1.42M"

def test_humanize_thousands():
    assert humanize_count(8_900) == "8.90K"

def test_humanize_small():
    assert humanize_count(42) == "42"
```

**Step 2: Run** → FAIL.

**Step 3: Implement:**
```python
def humanize_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.2f}K"
    return str(n)
```

**Step 4: Run** → PASS. **Step 5: Commit** `git commit -am "feat: humanize packet counts"`

### Task 1.3: Spike detection subtext

**Files:** `backend/app/metrics.py`, `backend/tests/test_metrics.py`

**Step 1: Failing tests:**
```python
from app.metrics import spike_subtext

def test_spike_positive():
    # current 45.2 vs rolling avg 11.0 → +311% (rounded)
    assert spike_subtext(current=45.2, rolling_avg=11.0) == "+311% spike detected"

def test_spike_none_when_flat():
    assert spike_subtext(current=10.0, rolling_avg=10.0) == "Nominal"

def test_spike_no_baseline():
    assert spike_subtext(current=10.0, rolling_avg=0.0) == "Nominal"
```

**Step 2: Run** → FAIL.

**Step 3: Implement:**
```python
def spike_subtext(current: float, rolling_avg: float, threshold_pct: float = 50.0) -> str:
    if rolling_avg <= 0:
        return "Nominal"
    pct = (current - rolling_avg) / rolling_avg * 100
    if pct >= threshold_pct:
        return f"+{pct:.0f}% spike detected"
    return "Nominal"
```

**Step 4: Run** → PASS. **Step 5: Commit**

---

## Milestone 2 — SQLite alert store (TDD)

### Task 2.1: DB schema + connection

**Files:** Create `backend/app/db.py`, Test `backend/tests/test_db.py`

**Step 1: Failing test** (uses a temp DB path):
```python
from app.db import Database

def test_init_creates_tables(tmp_path):
    db = Database(tmp_path / "t.db")
    db.init_schema()
    names = {r[0] for r in db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "alerts" in names
    assert "system_users" in names  # Phase-2 stub, created now
```

**Step 2: Run** → FAIL.

**Step 3: Implement** `backend/app/db.py`:
```python
import sqlite3
from pathlib import Path

class Database:
    def __init__(self, path: str | Path):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                alert_id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                fault_title TEXT NOT NULL,
                fault_description TEXT NOT NULL,
                severity_level TEXT NOT NULL,
                condition_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                acknowledgment_status TEXT NOT NULL DEFAULT 'Unacknowledged',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            -- Phase-2 stub: RBAC users live here (JWT auth added later)
            CREATE TABLE IF NOT EXISTS system_users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT,
                role TEXT NOT NULL DEFAULT 'viewer'
            );
            """
        )
        self.conn.commit()
```

**Step 4: Run** → PASS. **Step 5: Commit**

### Task 2.2: Upsert-with-dedup + acknowledge

**Files:** `backend/app/db.py`, `backend/tests/test_db.py`

**Step 1: Failing tests:**
```python
def test_upsert_dedups_by_condition(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:32:00Z")
    db.upsert_alert(device_id="SW-01", condition_key="SW-01:iface-down",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:33:00Z")
    rows = db.list_alerts(hours=48, now="2026-08-18T06:00:00Z")
    assert len(rows) == 1                      # deduped
    assert rows[0]["updated_at"] == "2026-08-18T05:33:00Z"  # refreshed

def test_acknowledge(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    aid = db.upsert_alert(device_id="SW-01", condition_key="k",
        fault_title="x", fault_description="y", severity_level="WARNING",
        now="2026-08-18T05:32:00Z")
    updated = db.acknowledge(aid, by="SuperAdmin")
    assert updated["acknowledgment_status"] == "Acknowledged by SuperAdmin"
```

**Step 2: Run** → FAIL.

**Step 3: Implement** (add to `Database`):
```python
    def upsert_alert(self, *, device_id, condition_key, fault_title,
                     fault_description, severity_level, now) -> str:
        cur = self.conn.execute(
            "SELECT alert_id FROM alerts WHERE condition_key=? AND status='OPEN'",
            (condition_key,))
        row = cur.fetchone()
        if row:
            self.conn.execute("UPDATE alerts SET updated_at=? WHERE alert_id=?",
                              (now, row["alert_id"]))
            self.conn.commit()
            return row["alert_id"]
        alert_id = "ALT-" + condition_key[:24].replace(":", "-") + "-" + now.replace(":", "")[-6:]
        self.conn.execute(
            """INSERT INTO alerts(alert_id,device_id,fault_title,fault_description,
               severity_level,condition_key,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (alert_id, device_id, fault_title, fault_description,
             severity_level, condition_key, now, now))
        self.conn.commit()
        return alert_id

    def acknowledge(self, alert_id: str, by: str) -> dict:
        self.conn.execute(
            "UPDATE alerts SET acknowledgment_status=? WHERE alert_id=?",
            (f"Acknowledged by {by}", alert_id))
        self.conn.commit()
        return dict(self.conn.execute(
            "SELECT * FROM alerts WHERE alert_id=?", (alert_id,)).fetchone())

    def list_alerts(self, hours: int, now: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM alerts ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]  # hours-window filtering added with real timestamps
```

**Step 4: Run** → PASS. **Step 5: Commit**

---

## Milestone 3 — Monitors (real network, integration-tested against localhost)

### Task 3.1: ICMP ping monitor

**Files:** Create `backend/app/monitors/__init__.py` (empty), `backend/app/monitors/icmp.py`, Test `backend/tests/test_icmp.py`

**Step 1: Failing test** (localhost is always reachable):
```python
import pytest
from app.monitors.icmp import ping_host

def test_ping_localhost_up():
    r = ping_host("127.0.0.1", count=2, timeout=1)
    assert r["reachable"] is True
    assert r["packet_loss"] == 0.0
    assert r["rtt_ms"] >= 0.0

def test_ping_unroutable_down():
    r = ping_host("192.0.2.1", count=1, timeout=1)  # TEST-NET, unreachable
    assert r["reachable"] is False
```

**Step 2: Run** → FAIL. (Note: icmplib may need privileges; it falls back to unprivileged sockets on macOS. If a test needs root, mark `@pytest.mark.skipif`.)

**Step 3: Implement** `backend/app/monitors/icmp.py`:
```python
from icmplib import ping

def ping_host(ip: str, count: int = 3, timeout: int = 1) -> dict:
    try:
        h = ping(ip, count=count, timeout=timeout, privileged=False)
        return {"reachable": h.is_alive, "rtt_ms": round(h.avg_rtt, 1),
                "packet_loss": round(h.packet_loss * 100, 1)}
    except Exception:
        return {"reachable": False, "rtt_ms": 0.0, "packet_loss": 100.0}
```

**Step 4: Run** → PASS. **Step 5: Commit**

### Task 3.2: SNMP interface poll

**Files:** Create `backend/app/monitors/snmp.py`, Test `backend/tests/test_snmp.py`

**Setup note for executor:** Install a local `snmpd` to test against
(`brew install net-snmp`, run `snmpd` with community `public`), OR write the test
to run against a configured lab host and `@pytest.mark.skipif` when
`SNMP_TEST_HOST` env is unset. Prefer the skip-guard so CI/dev without snmpd still passes.

**Step 1: Failing test:**
```python
import os, pytest
from app.monitors.snmp import poll_interface

HOST = os.environ.get("SNMP_TEST_HOST")

@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_poll_returns_counters():
    r = poll_interface(HOST, community="public", if_index=1)
    assert "in_octets" in r and "out_octets" in r
    assert r["oper_status"] in ("up", "down")
```

**Step 2: Run** → SKIP (or FAIL if HOST set and unimplemented).

**Step 3: Implement** `backend/app/monitors/snmp.py` using pysnmp v6 async API. Poll OIDs:
`ifInOctets.<idx>` `1.3.6.1.2.1.2.2.1.10`, `ifOutOctets.<idx>` `...16`,
`ifInUcastPkts .11`, `ifOutUcastPkts .17`, `ifOperStatus .8` (1=up,2=down).
```python
import asyncio
from pysnmp.hlapi.v3arch.asyncio import (
    get_cmd, SnmpEngine, CommunityData, UdpTransportTarget,
    ContextData, ObjectType, ObjectIdentity)

_OIDS = {
    "in_octets":  "1.3.6.1.2.1.2.2.1.10",
    "out_octets": "1.3.6.1.2.1.2.2.1.16",
    "in_pkts":    "1.3.6.1.2.1.2.2.1.11",
    "out_pkts":   "1.3.6.1.2.1.2.2.1.17",
    "oper_status":"1.3.6.1.2.1.2.2.1.8",
}

async def _get(host, community, if_index):
    out = {}
    for key, base in _OIDS.items():
        errI, errS, errIdx, binds = await get_cmd(
            SnmpEngine(), CommunityData(community, mpModel=1),
            await UdpTransportTarget.create((host, 161)), ContextData(),
            ObjectType(ObjectIdentity(f"{base}.{if_index}")))
        if errI or errS:
            raise RuntimeError(f"SNMP error: {errI or errS}")
        out[key] = int(binds[0][1])
    out["oper_status"] = "up" if out["oper_status"] == 1 else "down"
    return out

def poll_interface(host: str, community: str = "public", if_index: int = 1) -> dict:
    return asyncio.run(_get(host, community, if_index))
```

**Step 4: Run** → PASS/SKIP. **Step 5: Commit**

---

## Milestone 4 — Config, poller, in-memory state

### Task 4.1: Device inventory config

**Files:** Create `backend/app/config.py`, `backend/app/devices.yaml`, Test `backend/tests/test_config.py`

**Step 1:** `backend/app/devices.yaml` (example — executor edits with real EC2 IPs):
```yaml
poll_interval_seconds: 2
devices:
  - device_id: "SW-01"
    name: "Virtual Core Router"
    ip: "127.0.0.1"          # replace with EC2 public IP
    location: "AWS us-east-1"
    icon: "router"
    snmp_community: "public"
    if_index: 1
```

**Step 2: Failing test:**
```python
from app.config import load_config

def test_load_config(tmp_path):
    (tmp_path / "d.yaml").write_text(
        "poll_interval_seconds: 5\ndevices:\n  - device_id: SW-01\n"
        "    name: R1\n    ip: 127.0.0.1\n    location: L\n    icon: router\n"
        "    snmp_community: public\n    if_index: 1\n")
    cfg = load_config(tmp_path / "d.yaml")
    assert cfg.poll_interval_seconds == 5
    assert cfg.devices[0].device_id == "SW-01"
```

**Step 3: Implement** `backend/app/config.py` with dataclasses + `yaml.safe_load`.

**Step 4: Run** → PASS. **Step 5: Commit**

### Task 4.2: Poller & state store

**Files:** Create `backend/app/state.py`, `backend/app/poller.py`, `backend/app/alerting.py`, Tests for state + alerting.

**Design:** `StateStore` holds, per device: latest `TelemetryData` dict, a rolling
`deque` of samples (maxlen ~60), and previous octet counters+timestamp for delta.
`poller.tick(device)` = ping + SNMP → compute Mbps via `metrics.octets_to_mbps`,
humanize packets, build telemetry dict, push to state, then `alerting.evaluate()`
which calls `db.upsert_alert` on rule hits.

**Step 1: Failing test for alerting rules** (`backend/tests/test_alerting.py`) — pure, no network:
```python
from app.alerting import evaluate_conditions

def test_device_offline_is_critical():
    alerts = evaluate_conditions(device_id="SW-01", reachable=False,
        oper_status="up", mbps=0.0, rolling_avg=0.0, packet_loss=100.0)
    assert any(a["severity_level"] == "CRITICAL" for a in alerts)

def test_iface_down_is_critical():
    alerts = evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="down", mbps=0.0, rolling_avg=0.0, packet_loss=0.0)
    assert any("Offline" in a["fault_title"] for a in alerts)

def test_spike_is_warning():
    alerts = evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="up", mbps=45.0, rolling_avg=10.0, packet_loss=0.0)
    assert any(a["severity_level"] == "WARNING" for a in alerts)

def test_healthy_no_alerts():
    assert evaluate_conditions(device_id="SW-01", reachable=True,
        oper_status="up", mbps=10.0, rolling_avg=10.0, packet_loss=0.0) == []
```

**Step 2: Run** → FAIL.

**Step 3: Implement** `evaluate_conditions(...)` returning a list of dicts with
`condition_key, fault_title, fault_description, severity_level`. Rules per design §4.

**Step 4: Run** → PASS. **Step 5: Commit.**

**Step 6:** Implement `StateStore` + `poller.tick` (no dedicated unit test beyond a
smoke test that `tick` against `127.0.0.1` populates state without raising when SNMP
is absent — wrap SNMP in try/except so ping-only still yields status). Commit.

---

## Milestone 5 — FastAPI app

### Task 5.1: App factory, schemas, endpoints, background poll

**Files:** Create `backend/app/schemas.py` (Pydantic mirrors of Payloads 1 & 2 + device),
`backend/app/notifier.py`, `backend/app/auth.py`, `backend/app/main.py`,
Test `backend/tests/test_api.py` (FastAPI `TestClient`).

**Step 1:** Create the Phase-2 seams first (they must exist, do nothing yet):
```python
# backend/app/notifier.py
def send_push(alert: dict) -> None:
    """Phase-2 seam: APNs push sender. No-op in Phase 1."""
    return None
```
```python
# backend/app/auth.py
async def auth_dependency():
    """Phase-2 seam: JWT verify + RBAC. Pass-through in Phase 1."""
    return {"username": "SuperAdmin", "role": "admin"}
```

**Step 2: Failing API test** (seed state/db directly, don't rely on live network):
```python
from fastapi.testclient import TestClient
from app.main import create_app

def test_health():
    client = TestClient(create_app(start_poller=False))
    assert client.get("/health").json()["status"] == "ok"

def test_alerts_and_ack(tmp_path):
    app = create_app(start_poller=False, db_path=tmp_path / "t.db")
    client = TestClient(app)
    # seed one alert via the app's db
    app.state.db.upsert_alert(device_id="SW-01", condition_key="k",
        fault_title="Port 2 Offline", fault_description="Link down",
        severity_level="CRITICAL", now="2026-08-18T05:32:00Z")
    aid = client.get("/alerts").json()[0]["alert_id"]
    r = client.post(f"/alerts/{aid}/ack")
    assert "Acknowledged by" in r.json()["acknowledgment_status"]
```

**Step 3: Run** → FAIL.

**Step 4: Implement** `create_app(start_poller=True, db_path=...)`:
- Build `Database`, `init_schema`, `StateStore`, load config.
- Routes: `/health`, `/devices`, `/telemetry/{id}`, `/telemetry/{id}/history`,
  `/alerts`, `POST /alerts/{id}/ack` (calls `db.acknowledge` then `notifier.send_push`).
- Add permissive CORS (`allow_origins=["*"]`) so the Simulator/app can call it.
- If `start_poller`, use `apscheduler` BackgroundScheduler to run `poller.tick`
  for every device every `poll_interval_seconds`.
- Store `db`, `state`, `config` on `app.state`.

**Step 5: Run** → PASS. **Step 6: Commit.**

### Task 5.2: Manual live smoke test

**Step 1:** Point `devices.yaml` at your Mac (`127.0.0.1`) or a real EC2 host.
**Step 2:** Run `cd backend && ./.venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000`
**Step 3:** Verify: `curl -s localhost:8000/devices | python3 -m json.tool` and
`curl -s localhost:8000/telemetry/SW-01`. Expected: JSON with real ping status.
**Step 4:** Open `http://localhost:8000/docs` (auto OpenAPI) — screenshot for viva.
**Step 5: Commit** any config tweaks.

---

## Milestone 6 — iOS app (SwiftUI, Simulator)

> SwiftUI is preview-driven, not classic TDD. TDD applies only to model decoding.
> Executor creates the Xcode project via Xcode UI: **iOS App, SwiftUI, name `RMONDashboard`, iOS 16+**, then adds files under `ios/RMONDashboard/`.

### Task 6.1: Codable models + decode tests

**Files:** `ios/RMONDashboard/Models/{TelemetryData,DeviceAsset,FaultAlert}.swift`,
`ios/RMONDashboardTests/DecodeTests.swift`

- Models mirror the API JSON. `timestamp` decoded via `.iso8601` date strategy.
- **Decode test:** paste a sample Payload-1 / Payload-2 JSON string, decode, assert
  fields (`total_mbps == 45.2`, severity parsed). Run in Xcode test target → PASS.
- **Commit.**

### Task 6.2: Theme & reusable components

**Files:** `Theme/Colors.swift` (neon `cyan`, `criticalRed`, `warningGold`, backgrounds),
`Views/Components/{GlassCard,StatusIndicator,SeverityPill}.swift`.
- `GlassCard`: `RoundedRectangle` + `.background(.ultraThinMaterial)` + thin border + glow shadow.
- Force dark mode at app root (`.preferredColorScheme(.dark)`).
- Validate via SwiftUI Previews. **Commit.**

### Task 6.3: Networking service + config

**Files:** `Services/APIConfig.swift` (`static var baseURL` = `http://<MAC-LAN-IP>:8000`),
`Services/NetworkManager.swift` (`ObservableObject`, async/await URLSession, a
`Timer`/`Task` loop polling `/devices`, `/telemetry/{id}`, `/alerts` every 1s into
`@Published` arrays; appends telemetry to a rolling buffer for the chart),
`Services/NotificationService.swift` (protocol `NotificationService` + `InAppNotifier`
implementation; `APNsNotifier` left as documented stub — Phase-2 seam).
- Note: iOS ATS blocks plain HTTP — add an `NSAppTransportSecurity` /
  `NSAllowsLocalNetworking` exception in Info.plist for local dev. **Commit.**

### Task 6.4: Assets tab

**Files:** `Views/RootTabView.swift` (TabView: Assets/Telemetry/Alerts),
`Views/Assets/{AssetListView,AssetCard}.swift`.
- Header "Network Assets" + subtitle count ("3 Online • 1 Critical" from data).
- Scrolling list of `GlassCard`s: icon, name, IP/location subtext, glowing
  ONLINE(green)/OFFLINE(red) `StatusIndicator`. **Commit.**

### Task 6.5: Telemetry tab (live chart)

**Files:** `Views/Telemetry/{TelemetryView,RxTxCards,ExportButton}.swift`.
- Big bold cyan readout ("45.2 Mbps") + spike subtext from API.
- Swift `Charts` `LineMark` with cyan `AreaMark` gradient fill; X-axis labels
  "-60s / -40s / now" from the rolling buffer.
- Two RX/TX summary glass cards (Mbps + packet counts).
- Glowing cyan "Export SLA Report (PDF)" button → Phase-1 stub that renders a
  simple `UIGraphicsPDFRenderer` PDF and shows a share sheet. **Commit.**

### Task 6.6: Alerts tab + critical panel

**Files:** `Views/Alerts/{AlertLogView,AlertCard}.swift`,
`Views/Components/CriticalAlertPanel.swift`.
- "Alert Log" + subtitle ("Last 48 hours - N events").
- Incident cards: icon, fault title, timestamp, severity pill (red CRITICAL /
  gold WARNING), ack-status row.
- `CriticalAlertPanel`: lock-screen-styled overlay ("NETWORK MONITOR" header, red
  dot, "CRITICAL FAULT", description, Acknowledge/Ignore). `NetworkManager` shows
  it (via `InAppNotifier`) when a new CRITICAL alert appears; Acknowledge → `POST
  /alerts/{id}/ack`. **Commit.**

### Task 6.7: End-to-end run

**Step 1:** Start backend (`0.0.0.0:8000`), set `APIConfig.baseURL` to Mac LAN IP.
**Step 2:** Run app in Simulator; confirm Assets populate, chart animates, an
induced fault (stop snmpd / point a device at an unreachable IP) raises a CRITICAL
alert + panel, Acknowledge persists.
**Step 3:** Screenshot each tab for the viva. **Commit.**

---

## Milestone 7 — Wrap Phase 1

- Update `README.md`: how to run backend, set `devices.yaml`, set iOS `baseURL`,
  run in Simulator.
- Add a `PHASE2-TODO.md` capturing the mandated upgrades: **APNs push** (swap
  `APNsNotifier`, backend `notifier.send_push`, device-token registration) and
  **JWT + RBAC** (`auth.py` real verify, `system_users` table, login). Reference
  design doc §2.
- Final commit.

---

## Notes for the executor
- **DRY/YAGNI:** don't add auth, APNs, or CloudWatch in Phase 1 — only the seams.
- **TDD:** Milestones 1–5 are strict red→green→commit. Milestone 6 UI is
  preview-validated; only model decoding is unit-tested.
- **Frequent commits:** one per task as shown.
- If `icmplib`/`snmpd` need privileges on macOS, use the documented skip-guards so
  the pure-logic suite always stays green.
