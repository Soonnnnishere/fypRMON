# Phase 2 — JWT/RBAC + Full APNs Push — Design

**Date:** 2026-08-19 · **Project:** FYP RMON Dashboard (brand "Soonnies") · **Root:** `/Users/elvising/FYP`

## Context
Phase 1 shipped a real ICMP/SNMP monitoring backend (FastAPI + SQLite) and a SwiftUI
dashboard, both merged to `main`. Phase 1 deliberately left seams for the two upgrades
mandated before the final viva. Phase 2 fills them in:
1. **JWT transit auth + RBAC** backed by the `system_users` SQLite table.
2. **Full APNs push** — out-of-band delivery of critical faults.

The iOS app has moved from Swift Playgrounds to a real **Xcode iOS app**
(`ios/RMONDashboard/`) because a `.swiftpm` cannot hold the Push Notifications
entitlement. The SwiftUI code was reused verbatim; the `.swiftpm` stays as a frozen
reference. Xcode 26 synchronized folders auto-include source files.

## Decisions (from brainstorming)
- **Both** items this round: JWT/RBAC and full APNs.
- **Roles:** two — `admin` (read + acknowledge), `viewer` (read-only).
- **Xcode project:** user scaffolds it (done); agent prepares all files + entitlements + steps.
- **Test device:** Simulator first (validate notification UI via `xcrun simctl push`),
  physical iPhone later for true end-to-end APNs.
- **APNs auth:** token-based (`.p8`), sandbox environment for dev builds.
- Agent cannot run Xcode (Command Line Tools only) — verifies Swift via the macOS
  `ios/typecheck` harness (`swift build` + `swift run RMONChecks`), repointed at the Xcode
  source folder.

## A. Backend — JWT auth + RBAC
- **Deps (uv):** `PyJWT`. Password hashing via stdlib `hashlib.pbkdf2_hmac` (no extra dep),
  stored as `pbkdf2$<iterations>$<salt_hex>$<hash_hex>`.
- **`db.py`:** `get_user`, `create_user`, `seed_default_users` (seed `admin`/`viewer` if empty),
  plus a `device_tokens` table (for APNs).
- **`auth.py`** (replaces pass-through): `hash_password`, `verify_password`,
  `create_access_token(username, role)` (HS256, secret `RMON_JWT_SECRET`, ~12h exp),
  `current_user` dependency (Bearer decode; 401 on missing/invalid/expired),
  `require_role(*roles)` factory.
- **Endpoints:** `POST /auth/login` → `{access_token, token_type, role, username}`;
  `GET /auth/me`. `/devices`, `/telemetry/{id}`, `/telemetry/{id}/history`, `/alerts` now
  require `current_user`; `/health` stays public.
- **RBAC:** `POST /alerts/{id}/ack` requires role `admin` (viewer → 403); ack records the
  real username from the token (replaces hardcoded "SuperAdmin").

## B. Backend — APNs sender
- **Deps (uv):** `PyJWT`, `cryptography` (ES256), `httpx[http2]` (h2).
- **Config:** env vars — `APNS_KEY_PATH` (`.p8`), `APNS_KEY_ID`, `APNS_TEAM_ID`,
  `APNS_TOPIC` (bundle id), `APNS_ENV` (`sandbox`|`production`, default sandbox).
  `.p8` lives in git-ignored `backend/secrets/`.
- **`notifier.py`** (replaces no-op): sign APNs auth JWT (ES256, `kid`=Key ID, `iss`=Team ID,
  `iat`=now, cached ~1h); HTTP/2 POST to `https://api.{sandbox.}push.apple.com/3/device/<token>`
  with `apns-topic`, `apns-push-type: alert`, `apns-priority: 10`; body = `aps` alert
  ("CRITICAL FAULT" / fault_description) + custom `alert_id`, `device_id`. Iterate stored
  device tokens. If unconfigured (no `.p8`), no-op + log (so app/tests run without APNs).
- **Token registry:** `device_tokens` table; `POST /apns/register` (auth) upserts a token.
- **Dedup (fixes Phase-1 review finding):** add `notified` flag on `alerts`; poll cycle calls
  `send_push` once per NEW critical alert, never every tick.

## C. iOS (Xcode app)
- **Login:** `LoginView` (username/password) → `POST /auth/login`; token stored in Keychain,
  sent as `Authorization: Bearer` on all `LiveDataSource` requests. Login gates the dashboard;
  logout button; role shown in header.
- **RBAC UI:** `viewer` hides/disables Acknowledge (Alerts + critical panel).
- **APNs:** `AppDelegate` via `@UIApplicationDelegateAdaptor` — request `UNUserNotificationCenter`
  authorization, `registerForRemoteNotifications()`, capture device token in
  `didRegisterForRemoteNotificationsWithDeviceToken`, hex-encode, `POST /apns/register`;
  present notifications in foreground (`UNUserNotificationCenterDelegate`). UIKit/APNs code
  `#if canImport(UIKit)`-guarded for the macOS harness.
- **Harness:** repoint `ios/typecheck` symlink from `.swiftpm` to the Xcode source folder
  (`ios/RMONDashboard/RMONDashboard`), excluding `RMONDashboardApp.swift` (@main),
  `AppDelegate` if needed, and `Assets.xcassets`.

## D. Secrets, testing, Xcode steps
- **Secrets:** git-ignore `backend/secrets/`; APNs + JWT config via env vars.
- **Backend tests:** hash/verify roundtrip; login → token; `current_user` decode; invalid/expired
  → 401; RBAC viewer ack → 403, admin ack → 200 records username; APNs payload + auth-JWT
  builder (test EC P-256 key) with mocked httpx asserting URL/headers/body; dedup (once).
- **iOS:** login decode + token attach; harness compile-check the new files.
- **User does in Xcode:** Signing & Capabilities → **+ Push Notifications**; confirm Team +
  bundle id; provide `.p8` + Key ID + Team ID. Simulator: `xcrun simctl push` for UI;
  physical iPhone for true end-to-end APNs.

## Out of scope (Phase 2)
Token refresh/rotation, multi-tenant users beyond the two seeded roles, production APNs
environment switch UI, EC2 deployment (separate follow-up).
