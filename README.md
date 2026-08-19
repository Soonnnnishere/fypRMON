# API-Driven RMON Mobile Network Monitoring Dashboard

**Brand:** Soonnies · **FYP** · An SRE-style tool: a native SwiftUI iOS dashboard fed by a
Python REST API that performs **real** network monitoring — ICMP ping + SNMP/RMON polling
of AWS EC2 Ubuntu hosts running `snmpd`.

- Design: [`docs/plans/2026-08-18-rmon-monitoring-design.md`](docs/plans/2026-08-18-rmon-monitoring-design.md)
- Plan: [`docs/plans/2026-08-18-rmon-monitoring-plan.md`](docs/plans/2026-08-18-rmon-monitoring-plan.md)
- Phase-2 upgrades (mandated before viva): [`PHASE2-TODO.md`](PHASE2-TODO.md)

## Status
- ✅ **Backend (Phase 1)** — FastAPI API + real ICMP/SNMP poller + SQLite alert store. 39 tests.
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
Edit `backend/app/devices.yaml` — set each device's `ip` (EC2 public IP), `snmp_community`,
and `if_index`. The default points at `127.0.0.1` (ping works; no local snmpd, so throughput
reads 0.0 — that's expected).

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

### Phase-2 seams already wired (swap in later, no rewrite)
- `app/notifier.py` `send_push` — no-op now; APNs push later.
- `app/auth.py` `current_user` — pass-through now; JWT verify + RBAC later.
- `system_users` SQLite table — created now; RBAC users later.
