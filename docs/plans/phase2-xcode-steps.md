# Phase 2 — Xcode capability + push testing checklist (user-driven)

These steps happen in Xcode / the Apple Developer portal and can't be automated by the
agent. Bundle id: `fyp.RMONDashboard` (app at `ios/RMONDashboard/`).

## 1. Signing
- Target ▸ **Signing & Capabilities** ▸ select your **Team**.
- Confirm the bundle identifier is `fyp.RMONDashboard`.
- Note: renaming this to a more on-brand id later (e.g. something under `com.soonnies.…`) is
  optional. If you do rename it, the exact same bundle id must then be used consistently in
  three places: the Xcode target's bundle identifier, the App ID registered in the Apple
  Developer portal, and the `APNS_TOPIC` env var below — a mismatch in any one of them
  silently breaks push delivery.

## 2. Add the Push Notifications capability
- **+ Capability ▸ Push Notifications**. This creates (or links) an
  `aps-environment` entitlement in `RMONDashboard.entitlements`.
- **IMPORTANT:** if the entitlements file already existed before adding the capability,
  Xcode sometimes creates a *new* entitlements file instead of updating the existing one.
  Check the target's **Build Settings ▸ Signing ▸ Code Signing Entitlements** and make sure
  it points at `RMONDashboard.entitlements` (the one with `aps-environment` in it). If Xcode
  generated a duplicate, merge them and delete the stray file so there's exactly one
  entitlements file wired to the build setting.
- Optional: **+ Capability ▸ Background Modes ▸ Remote notifications** (lets the app react to
  silent/background pushes, not required for the visible alert banner test below).

## 3. Apple Developer portal
- **Certificates, Identifiers & Profiles ▸ Identifiers** ▸ select the App ID for
  `fyp.RMONDashboard` ▸ ensure **Push Notifications** is enabled.
- **Keys** ▸ create a new **APNs Auth Key** (`.p8`), enable the **Apple Push Notifications
  service (APNs)** capability on it, and download it — it downloads **once only**.
- Note down:
  - **Key ID** (10-char, shown next to the key in the portal)
  - **Team ID** (top-right of the portal, or Membership page)

## 4. Place the key + export backend env vars
Put the downloaded `.p8` in `backend/secrets/` (git-ignored — see `.gitignore`). Then, before
running the backend, export:

```bash
export APNS_KEY_PATH=backend/secrets/AuthKey_XXXXX.p8
export APNS_KEY_ID=XXXXXXX
export APNS_TEAM_ID=YYYYYYY
export APNS_TOPIC=fyp.RMONDashboard
export APNS_ENV=sandbox   # or "production" for a physical device outside dev/TestFlight sandbox

# Auth: REQUIRED for production. Falls back to an insecure dev default if unset.
export RMON_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
```

Replace `AuthKey_XXXXX.p8`, `APNS_KEY_ID`, and `APNS_TEAM_ID` with the values from step 3.

## 5. Simulator push UI test (no real APNs needed)
This verifies the app's notification UI without needing a device or Apple's servers.

1. Run the app in the Simulator (press Run in Xcode).
2. Create `push.json`:
   ```json
   { "aps": { "alert": { "title": "CRITICAL FAULT", "body": "Port 2 (ENI 2) Offline" }, "sound": "default" }, "alert_id": "ALT-9042", "device_id": "SW-03" }
   ```
3. With the app running in the foreground/background, send it:
   ```bash
   xcrun simctl push booted fyp.RMONDashboard push.json
   ```
4. A notification banner ("CRITICAL FAULT — Port 2 (ENI 2) Offline") should appear.

`push.json` is git-ignored — don't commit it.

## 6. Physical device end-to-end (later, requires a paid Apple Developer account)
1. Run the app on a physical iPhone signed with your Team.
2. Confirm the device registers its push token — check the backend logs / DB for a hit on
   `POST /apns/register`.
3. Induce a real critical fault on a monitored asset (e.g. stop `snmpd` on one of the EC2
   hosts, or make its IP unreachable) and let the poller detect it.
4. Confirm the push notification arrives on the device via the real backend → Apple APNs
   path (not the simulator shortcut from step 5).

## See also
- Backend auth + APNs env var reference and login testing: `README.md` (Phase 2 section).
