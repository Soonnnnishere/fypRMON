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
| `APNS_TOPIC` | APNs topic — the app's bundle id, `com.soonnies.RMONDashboard` |
| `APNS_ENV` | `sandbox` (default) or `production` |

The `.p8` key belongs in `backend/secrets/` (git-ignored — only `backend/secrets/.gitkeep`
is tracked). Full setup walkthrough, including the Xcode Push Notifications capability and
Apple Developer portal steps:
[`docs/plans/phase2-xcode-steps.md`](docs/plans/phase2-xcode-steps.md).

**Simulator push UI test** (no real APNs needed — verifies the app renders the alert):
```bash
xcrun simctl push booted com.soonnies.RMONDashboard push.json
```
where `push.json` (git-ignored) looks like:
```json
{ "aps": { "alert": { "title": "CRITICAL FAULT", "body": "Port 2 (ENI 2) Offline" }, "sound": "default" }, "alert_id": "ALT-9042", "device_id": "SW-03" }
```

**Physical device end-to-end** requires a paid Apple Developer account, the Push
Notifications capability added in Xcode, and a real APNs `.p8` key — see
[`docs/plans/phase2-xcode-steps.md`](docs/plans/phase2-xcode-steps.md) for the full checklist.
