# Backend Follow-ups — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** Close the Phase-1/2 engineering follow-ups from `PHASE2-TODO.md`: alert auto-recovery, `/alerts?hours=` time-window filtering (+ prune), SNMP polling efficiency, shared spike constant, and a deprecation-warning filter.

**Tech Stack:** Python FastAPI, pysnmp 6.2, SQLite, pytest. Backend venv: uv/CPython 3.12 (`cd backend && ./.venv/bin/pytest`). Branch: `backend-followups`.

**Global constraints:**
- iOS/API contract UNCHANGED: `/alerts` keeps its response shape (the `Alert` schema / iOS `FaultAlert`); do NOT add/remove response fields. Recovery is expressed purely by which rows are returned.
- Full suite MUST stay green each task (currently 63 passed / 1 skip).
- Timestamps are ISO-8601 UTC strings from `iso_utc(...)` (e.g. `2026-08-19T17:44:13Z`) — they sort lexicographically.

---

## Task 1: SNMP polling efficiency — one round-trip per device (TDD)

**Problem:** `snmp.py` builds a new `SnmpEngine()` and does a separate `getCmd` (asyncio.run) per OID — 5 network round-trips per device per tick, so a full cycle exceeds the 1s interval and ticks coalesce/skip.

**Fix:** reuse a single module-level `SnmpEngine`, and batch all 5 OIDs into ONE `getCmd` call (getCmd accepts multiple `ObjectType`s and returns all varBinds together). 5 round-trips → 1.

**Files:** modify `backend/app/monitors/snmp.py`; Test `backend/tests/test_snmp.py`.

**Step 1 — update/extend tests.** Keep the existing v3 auth tests. Change the monkeypatched `getCmd` to reflect a SINGLE call returning ALL varBinds (a list of 5 `(ObjectType, value)` pairs in `_OIDS` order), and assert the returned dict still has all 5 keys + `oper_status` mapping. Keep the unknown-protocol KeyError test and the skip-guarded live test. Add a test asserting `_get` issues exactly ONE `getCmd` call (e.g. a counter in the fake).

**Step 2 — implement.** In `snmp.py`:
- Create one shared engine: `_ENGINE = SnmpEngine()` at module level.
- `async def _get(host, port, user_data, if_index)`: build the 5 `ObjectType(ObjectIdentity(f"{base}.{if_index}"))` and pass them ALL to a single `getCmd(_ENGINE, user_data, UdpTransportTarget((host,port)), ContextData(), *objtypes)`. Then map the returned varBinds back to keys by their position (same order as `_OIDS`). Preserve: `errorIndication or errorStatus` → `RuntimeError`; `oper_status` 1→"up" else "down"; values via `int(...)`.
- `poll_interface(host, *, snmp, if_index, port=161)` unchanged signature; still `asyncio.run(_get(...))`.
- Keep `build_user_data` + the `_AUTH`/`_PRIV` maps unchanged.

**Step 3 — run** `./.venv/bin/pytest -q` → GREEN. **Commit** `perf: batch snmp OIDs into one getCmd + reuse engine`.

---

## Task 2: Alert lifecycle — auto-recovery + hours filtering + prune (TDD)

**Files:** modify `backend/app/db.py`, `backend/app/poller.py`, `backend/app/main.py`; Tests `backend/tests/test_db_phase2.py`, `backend/tests/test_poller.py`, `backend/tests/test_api.py`.

### 2a. Auto-recovery (`db.py` + `poller.py`)
- Add `db.resolve_stale_alerts(device_id, active_condition_keys, now) -> int`: for the given device, set `status='RESOLVED', updated_at=now` on every row where `status='OPEN'` AND `condition_key` NOT among `active_condition_keys`. Return the count resolved. Handle the empty-list case (device fully healthy → resolve ALL its OPEN alerts) — build the SQL safely (don't emit `NOT IN ()`). Lock-guarded.
- In `poller.tick`: collect the `condition_key`s that fired this cycle (from `evaluate_conditions`), upsert them as today, THEN call `db.resolve_stale_alerts(device.device_id, fired_keys, telemetry["timestamp"])` so any OPEN alert for this device that no longer fires is closed.

### 2b. Hours filtering + prune (`db.py`)
- `list_alerts(hours, now)`: return only rows with `status='OPEN'` AND `updated_at >= cutoff`, where `cutoff` = `now` minus `hours` (parse `now` ISO with `datetime.fromisoformat(now.replace("Z","+00:00"))`, subtract `timedelta(hours=hours)`, reformat with the same `iso_utc`-style `...Z`). ORDER BY updated_at DESC. (Resolved alerts stay in the table as history but drop out of `/alerts`.)
- Add `db.prune_resolved_alerts(now, retain_hours=24) -> int`: DELETE rows where `status='RESOLVED'` AND `updated_at < (now - retain_hours)`. Bounds the table.
- In `main.py` `_poll_cycle`: after the per-device ticks, call `db.prune_resolved_alerts(iso_utc(now))` once per cycle (cheap).

### iOS/API: unchanged
`/alerts` still returns `list[Alert]` with the same fields; `_to_alert` unchanged. Only the *set* of rows changes (OPEN + within window).

**Tests:**
- `test_db_phase2.py`: resolve_stale_alerts closes an OPEN alert not in the active set, leaves an active one OPEN, and resolves ALL when active set is empty; list_alerts excludes rows older than `hours` and excludes RESOLVED; prune deletes old resolved rows.
- `test_poller.py`: fire an offline alert (3 fails) → OPEN; then a successful tick (condition clears) → that alert becomes RESOLVED (assert via db).
- `test_api.py`: keep the existing `/alerts` auth + shape assertions green (fired OPEN alert within window still shows).

**Run** full suite → GREEN. **Commit** `feat: alert auto-recovery + hours-window filtering + prune`.

---

## Task 3: Cleanup — shared spike constant + deprecation-warning filter (TDD)

**Files:** modify `backend/app/metrics.py`, `backend/app/alerting.py`, `backend/pytest.ini`; Test `backend/tests/test_metrics.py` (or existing).

- **Shared spike constant:** define `SPIKE_THRESHOLD_PCT = 50.0` in `app/metrics.py`; make `spike_subtext(..., threshold_pct=SPIKE_THRESHOLD_PCT)` use it as default; in `app/alerting.py` replace its local `SPIKE_THRESHOLD_PCT = 50.0` with `from app.metrics import SPIKE_THRESHOLD_PCT` (metrics does NOT import alerting → no cycle). Behavior identical (still 50.0).
- **Deprecation-warning filter:** in `backend/pytest.ini` add under `[pytest]`:
  ```
  filterwarnings =
      ignore::DeprecationWarning:pysnmp.*
      ignore::DeprecationWarning:pysmi.*
  ```
  (Scoped to pysnmp/pysmi so real project warnings still surface. If the module-scoped form doesn't catch them, fall back to `ignore::DeprecationWarning` and note it.)

**Tests:** a small assertion that `alerting.SPIKE_THRESHOLD_PCT is metrics.SPIKE_THRESHOLD_PCT` (same value/source); confirm the suite runs with noticeably fewer warnings.

**Run** full suite → GREEN (warnings count drops). **Commit** `refactor: share spike threshold constant; chore: filter pysnmp deprecation warnings`.

---

## Notes for the executor
- **TDD:** red→green→commit per task; the FULL suite must be green before each commit.
- **Do NOT touch `ios/`** or change the `/alerts` response schema.
- **pysnmp batching:** verify the multi-ObjectType `getCmd` returns varBinds in the same order as passed; map by index against `_OIDS` keys. If the installed pysnmp returns them differently, map by matching the OID prefix instead.
