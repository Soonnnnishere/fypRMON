# API-Driven RMON Mobile Network Monitoring Dashboard — Design

**Date:** 2026-08-18
**Brand:** "Soonnies" · **Project:** FYP · **Root:** `/Users/elvising/FYP`

## 1. Overview

A native SwiftUI (iOS 16+) SRE dashboard fed by a Python REST API that performs
**real** network monitoring — ICMP ping + SNMP/RMON polling — of AWS EC2 Ubuntu
hosts running `snmpd`. Dark, glassmorphic "cyber-chic" UI with three tabs:
Assets · Telemetry · Alerts.

## 2. Decisions (from brainstorming)

| Topic | Decision |
|---|---|
| Data source | **Real monitoring** (not mocked) |
| Methods | **ICMP ping** + **SNMP/RMON polling** |
| SNMP targets | **AWS EC2 Ubuntu hosts running `snmpd`** |
| Backend host | **Local now, EC2 later** |
| Alerts/storage | **SQLite** + real **acknowledge (write-back) API** |
| Notifications | **Phase 1:** in-app lock-screen-style panel · **Phase 2:** full APNs |
| Auth | **Phase 1:** none · **Phase 2:** JWT transit auth + RBAC via `system_users` SQLite table |

### Phased delivery
- **Phase 1 (working Simulator demo, today):** no auth, in-app notification panel.
- **Phase 2 (MANDATED before final viva):**
  1. Full **APNs** push (prove out-of-band delivery when app is closed).
  2. **JWT-signed** API transit auth + strict **RBAC** with users in `system_users` SQLite table.
- Phase-1 code must include seams so Phase 2 needs no rewrite.

## 3. Architecture

Monorepo: `backend/` (Python) + `ios/` (SwiftUI Xcode project).

```
FYP/
├── backend/
│   ├── app/ main.py, config.py, devices.yaml, db.py,
│   │        monitors/{icmp.py,snmp.py}, poller.py, alerting.py,
│   │        notifier.py (push hook), auth.py (middleware seam)
│   └── requirements.txt
└── ios/RMONDashboard/  Models · Services · ViewModels · Views · Theme
```

**Backend framework:** FastAPI + uvicorn (async, auto OpenAPI docs, Pydantic
schemas mirroring the JSON payloads, clean auth seam).
**Libraries:** `pysnmp` (async SNMP), `icmplib` (ping), `PyYAML`, `apscheduler`
(background poll loop), stdlib `sqlite3`.

**Data flow:** an in-process background **poller** probes every device every N
seconds (ICMP + SNMP), computes throughput from `ifInOctets`/`ifOutOctets`
deltas, keeps latest + rolling history in memory, and writes alert events to
SQLite. REST endpoints only read this state, so iPhone polling never blocks on
live SNMP.

## 4. API Contract

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/devices` | Assets list + current status |
| GET | `/telemetry/{device_id}` | Latest metrics (spec Payload 1) |
| GET | `/telemetry/{device_id}/history?window=60` | Rolling series for the live chart |
| GET | `/alerts?hours=48` | Alert log (spec Payload 2) |
| POST | `/alerts/{alert_id}/ack` | Acknowledge a fault (write-back) |
| GET | `/health` | Liveness |

- `/devices` item: `device_id,name,ip,location,icon,status,rtt_ms,packet_loss`.
- `/telemetry/{id}`: exact spec Payload 1; `rx/tx_packets` humanized ("1.42M");
  `"+312% spike"` subtext derived server-side from delta vs rolling average.
- `/alerts`: exact spec Payload 2.
- `POST .../ack`: sets `acknowledgment_status="Acknowledged by SuperAdmin"`
  (Phase 2: real username from JWT).

**Alert rules** (`alerting.py`, per poll, deduped one-open-per condition):
- ICMP timeout / 100% loss → CRITICAL "Device Offline".
- SNMP `ifOperStatus` down → CRITICAL "Port X Offline".
- Throughput spike vs rolling avg → WARNING "Traffic spike".
- High packet loss but reachable → WARNING.

## 5. iOS App (SwiftUI, MVVM)

- **Models** (Codable, ISO8601 `Date`): `TelemetryData`, `DeviceAsset`, `FaultAlert`.
- **Services:** `NetworkManager` (URLSession async/await, 1s polling, `@Published`
  arrays); `NotificationService` protocol → `InAppNotifier` now, `APNsNotifier`
  stub for Phase 2.
- **ViewModels:** `AssetsVM`, `TelemetryVM`, `AlertsVM` (`ObservableObject`).
- **Views:** `RootTabView`; Assets (list + glass cards + glowing status);
  Telemetry (Swift Charts cyan-gradient line, "-60s/-40s/now", RX/TX cards,
  Export SLA Report button); Alerts (log, severity pills, ack status);
  `CriticalAlertPanel` lock-screen-style overlay (Acknowledge/Ignore).
- **Theme:** forced dark, `.ultraThinMaterial` glassmorphism, neon cyan/red/gold.
- **Config:** `APIConfig.baseURL` = Mac LAN IP now → EC2 public IP later.

### Phase-2 seams (built in Phase 1)
- iOS: `NotificationService` protocol swap + device-token registration hook.
- Backend: `notifier.py` push hook, `auth.py` pass-through middleware,
  `system_users` table stub.
- Export SLA Report (PDF): stubbed client-side PDF in Phase 1.

## 6. Testing
- Backend: unit tests for octet-delta → Mbps math, packet humanizer, alert
  dedup, and ack write path; SNMP/ICMP monitors tested against a local `snmpd`
  and localhost ping.
- iOS: preview-driven UI with sample JSON; decode tests for the three models.

## 7. Out of scope (Phase 1)
Auth/login, APNs, AWS CloudWatch, multi-user RBAC — deferred to Phase 2.
