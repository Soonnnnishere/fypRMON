# API-Driven RMON Mobile Network Monitoring Dashboard

**Brand:** Soonnies · **FYP** · An SRE-style tool: a native SwiftUI iOS dashboard fed by a
Python REST API that performs **real** network monitoring — ICMP ping + SNMP/RMON polling
of AWS EC2 Ubuntu hosts running `snmpd`.

- Design: [`docs/plans/2026-08-18-rmon-monitoring-design.md`](docs/plans/2026-08-18-rmon-monitoring-design.md)
- Plan: [`docs/plans/2026-08-18-rmon-monitoring-plan.md`](docs/plans/2026-08-18-rmon-monitoring-plan.md)
- Phase-2 upgrades (mandated before viva): [`PHASE2-TODO.md`](PHASE2-TODO.md)

## Status
- ✅ **Backend (Phase 1)** — FastAPI API + real ICMP/SNMP poller + SQLite alert store. 61 tests passing, 1 skipped.
- ✅ **iOS app (Phase 1)** — SwiftUI dashboard as a **Swift Playgrounds App** (`ios/RMONDashboard.swiftpm`). Dark glassmorphic Assets/Telemetry/Alerts + critical panel, Swift Charts, Mock/Live data toggle.

## iOS app (Swift Playgrounds)

Built as a `.swiftpm` App Playground (no Xcode needed).

### Open & run
1. Open **Swift Playgrounds** on your Mac → File ▸ Open ▸ select `ios/RMONDashboard.swiftpm`.
2. Press **Run**. It starts in **Mock** mode (built-in animated demo data), so it works standalone.
3. To use real data: start the backend (below), then flip the **Mock/Live** toggle in the Assets tab header. Live hits `http://localhost:8000`.
   - Note: plain-HTTP localhost may be blocked by App Transport Security in Playgrounds (no editable Info.plist). If Live shows an error banner, Mock still demos the full UI.

### Verify without Xcode (macOS type-check + runtime checks harness)
The app can't be built by Xcode here, so `ios/typecheck` symlinks the app sources into a plain SwiftPM package and compiles/tests them against the macOS SDK:
```bash
cd ios/typecheck
swift build            # compiles all app sources (macOS SDK); iOS-only code is #if-guarded
swift run RMONChecks   # runs model-decode + mock-data runtime assertions (XCTest is unavailable in CLT)
```

## Backend

Layered: `metrics` (pure math) → `db` (SQLite) → `monitors/{icmp,snmp}` → `config`/`state`/`alerting`
→ `poller` (one probe tick) → `main` (FastAPI + APScheduler background poller).

### Setup (one-time)
This machine's Homebrew Python 3.12 has a broken `ensurepip`/pip (empty `platform.mac_ver()`
on macOS 26), so we use **`uv`** with a uv-managed CPython 3.12:
```bash
cd backend
uv venv .venv --python 3.12.14
uv pip install --python .venv/bin/python -r requirements.txt
```

### Configure devices
`backend/app/devices.yaml` is **git-ignored** (it holds real host IPs/creds). Copy the
template and fill in your own EC2 public IPs:
```bash
cp backend/app/devices.example.yaml backend/app/devices.yaml
```
Edit `devices.yaml`, replacing `YOUR_ROUTER_EC2_PUBLIC_IP` / `YOUR_SWITCH_EC2_PUBLIC_IP`
with the real EC2 public IPs of your `snmpd`-running Ubuntu hosts. See
[Real device monitoring (SNMPv3)](#real-device-monitoring-snmpv3) below for the full schema.

### Run
```bash
cd backend
./.venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```
Interactive API docs (great for the viva): http://localhost:8000/docs

### Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/devices` | Assets list + current ONLINE/OFFLINE status |
| GET | `/telemetry/{device_id}` | Latest metrics (spec Payload 1) |
| GET | `/telemetry/{device_id}/history?window=60` | Rolling throughput series for the live chart |
| GET | `/alerts?hours=48` | Alert log (spec Payload 2) |
| POST | `/alerts/{alert_id}/ack` | Acknowledge a fault (write-back) |

### Test
```bash
cd backend && ./.venv/bin/pytest -v
```

### Real device monitoring (SNMPv3)
Devices are polled over **SNMPv3 authPriv** (no more v1/v2c community strings). Each entry
in `devices.yaml` looks like:
```yaml
devices:
  - device_id: "RT-01"
    name: "Virtual Core Router"
    ip_address: "YOUR_ROUTER_EC2_PUBLIC_IP"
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
```
- **`snmp`** — SNMPv3 authPriv credentials for that device. The demo template ships user
  `rmon_admin`, auth SHA / `fyp12345`, priv AES / `fyp12345` — this is **demo-grade only,
  not production-safe**; use your own secret in any real deployment.
- **`interfaces`** — one entry per monitored interface (`port_identifier` is the display
  label, `if_index` the SNMP ifIndex, `max_capacity_mbps` the link's rated capacity used for
  congestion math). The dashboard currently polls each device's first (primary) interface.
- **`settings`** (top-level, shared across all devices):
  - `polling_interval_seconds` — poller tick interval.
  - `icmp_timeout_seconds` — per-ping timeout.
  - `icmp_failure_threshold` — consecutive ICMP failures required before a device flips to
    **OFFLINE** (debounced — a single dropped ping no longer flaps the status; the streak
    resets on the next successful ping).
  - `congestion_threshold_percent` — utilization threshold for the **Congestion** alert:
    fired (severity `WARNING`) when `max(rx_mbps, tx_mbps) / max_capacity_mbps * 100` reaches
    or exceeds this value (default 85%).

**Network requirements:** the EC2 host must allow ICMP (ping) and UDP/161 (SNMP) inbound
from wherever the backend runs — open both in the EC2 security group, and confirm `snmpd` is
running and configured for the same SNMPv3 user/auth/priv settings as `devices.yaml`.

### Phase-2 seams already wired (swap in later, no rewrite)
- `app/notifier.py` `send_push` — no-op now; APNs push later.
- `app/auth.py` `current_user` — pass-through now; JWT verify + RBAC later.
- `system_users` SQLite table — created now; RBAC users later.

## Phase 2 — Auth & APNs push

### Login
The backend seeds two default users on first run (`system_users` table). All data
endpoints (`/devices`, `/telemetry/*`, `/alerts*`) now require a bearer token.

| Username | Password | Role |
|---|---|---|
| `admin` | `admin123` | admin |
| `viewer` | `viewer123` | viewer |

**Change these before any production deployment.**

```bash
curl -s -X POST http://localhost:8000/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}'
# -> {"access_token": "...", "token_type": "bearer"}

curl -s http://localhost:8000/devices -H "Authorization: Bearer <access_token>"
```

### `RMON_JWT_SECRET`
JWTs are signed with `RMON_JWT_SECRET`. If unset, the backend falls back to an **insecure
dev default** — this is fine for local development but **must** be set to a strong random
value for production:
```bash
export RMON_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
```

### APNs push notifications
Env vars consumed by `app/notifier.py` (all optional — if `APNS_KEY_PATH` is unset, push is
a no-op and nothing crashes):

| Var | Purpose |
|---|---|
| `APNS_KEY_PATH` | Path to the APNs `.p8` auth key |
| `APNS_KEY_ID` | Key ID from the Apple Developer portal |
| `APNS_TEAM_ID` | Apple Developer Team ID |
| `APNS_TOPIC` | APNs topic — the app's bundle id, `fyp.RMONDashboard` |
| `APNS_ENV` | `sandbox` (default) or `production` |

The `.p8` key belongs in `backend/secrets/` (git-ignored — only `backend/secrets/.gitkeep`
is tracked). Full setup walkthrough, including the Xcode Push Notifications capability and
Apple Developer portal steps:
[`docs/plans/phase2-xcode-steps.md`](docs/plans/phase2-xcode-steps.md).

**Simulator push UI test** (no real APNs needed — verifies the app renders the alert):
```bash
xcrun simctl push booted fyp.RMONDashboard push.json
```
where `push.json` (git-ignored) looks like:
```json
{ "aps": { "alert": { "title": "CRITICAL FAULT", "body": "Port 2 (ENI 2) Offline" }, "sound": "default" }, "alert_id": "ALT-9042", "device_id": "SW-03" }
```

**Physical device end-to-end** requires a paid Apple Developer account, the Push
Notifications capability added in Xcode, and a real APNs `.p8` key — see
[`docs/plans/phase2-xcode-steps.md`](docs/plans/phase2-xcode-steps.md) for the full checklist.
