# Phase 2 — Mandated upgrades before final viva

These were agreed during brainstorming as required for the final presentation.
Phase-1 code already contains the seams so these drop in without a rewrite.

## 1. Full APNs push notifications (out-of-band delivery)
Prove critical alerts reach the phone even when the app is closed.
- **Backend:** replace `app/notifier.py send_push` no-op with a real APNs sender
  (device-token registry + HTTP/2 to Apple). **Add already-notified tracking** so open
  CRITICAL alerts aren't re-pushed every poll tick (see the comment in `_poll_cycle`).
- **iOS:** implement the `APNsNotifier` behind the `NotificationService` protocol + a
  device-token registration hook.
- Requires a paid Apple Developer account + push certificates/keys.

## 2. JWT transit auth + RBAC (`system_users` table)
- **Backend:** replace `app/auth.py current_user` pass-through with real JWT verify;
  enforce roles from the `system_users` SQLite table (already stubbed in `db.py`).
  Add login/token endpoints. `/ack` records the real authenticated username.
- **iOS:** login screen + token storage; send `Authorization: Bearer` on requests.

## 3. Deploy backend to EC2
Move from local dev to a public EC2 host (Elastic IP), polling the snmpd targets;
point the iOS `APIConfig.baseURL` at it over HTTPS.

---

## Engineering follow-ups surfaced during Phase-1 review (fix alongside Phase 2)
- **`db.list_alerts` ignores `hours`/`now`** — implement real time-window filtering.
  Today `/alerts?hours=` is unfiltered and the notifier loop rescans ALL open criticals.
- **Alert resolution/recovery** — a recovered device keeps its stale `OPEN` alert forever;
  add auto-close when the condition clears (and prune old alerts so the table is bounded).
- **SNMP polling cost** — `_get` builds a new `SnmpEngine()` + `asyncio.run` per OID per
  device per tick; a slow/dead host's ~ping+SNMP time can exceed `poll_interval_seconds`,
  causing coalesced/skipped ticks. Consider batching OIDs in one SNMP request, reusing the
  engine, and/or concurrent per-device polling.
- **Shared spike threshold** — `50.0` is duplicated in `metrics.spike_subtext` and
  `alerting.SPIKE_THRESHOLD_PCT`; extract a shared constant before tuning.
- **pysnmp/pysmi DeprecationWarnings** — two third-party warnings on import; add a scoped
  `filterwarnings` in `pytest.ini` if you want fully clean output.
