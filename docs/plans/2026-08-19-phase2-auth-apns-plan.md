# Phase 2 — JWT/RBAC + APNs — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or subagent-driven-development) to implement this plan task-by-task.

**Goal:** Add JWT auth + RBAC and full APNs push to the RMON dashboard, filling the Phase-1 seams.

**Architecture:** Backend gains a real `auth.py` (pbkdf2 password hashing + PyJWT HS256 tokens), a `current_user`/`require_role` dependency layer over the existing FastAPI routes, a `system_users`-backed login, and a real `notifier.py` that signs an ES256 APNs auth JWT and HTTP/2-POSTs alert pushes to Apple, deduped per new critical alert. iOS (now an Xcode app) gains a login gate, Keychain token, role-gated Acknowledge, and an `AppDelegate` that registers for remote notifications and posts its device token to the backend.

**Tech Stack:** Python FastAPI, PyJWT, cryptography (ES256), httpx[http2], stdlib hashlib/sqlite3, pytest · SwiftUI/UIKit (Xcode iOS app), UserNotifications, Keychain.

**Global constraints:**
- Backend `.venv` is uv-managed CPython 3.12; run tests `cd backend && ./.venv/bin/pytest`.
- APNs `send_push` MUST no-op (not crash) when unconfigured, so app + tests run without a `.p8`.
- Notifier fires ONCE per new CRITICAL alert (dedup via `alerts.notified`), never every tick.
- Roles: `admin` (read + ack), `viewer` (read-only). `/health` public; other data endpoints require auth.
- iOS UIKit/APNs code guarded `#if canImport(UIKit)` so the macOS `ios/typecheck` harness compiles it.
- Never commit the `.p8`; git-ignore `backend/secrets/`.

---

## Task 1: Add backend dependencies

**Files:** Modify `backend/requirements.txt`

**Step 1:** Append to `backend/requirements.txt`:
```
PyJWT==2.*
cryptography==43.*
h2==4.*
```
**Step 2:** Install: `cd backend && /opt/homebrew/bin/uv pip install --python .venv/bin/python -r requirements.txt`
Expected: installs cleanly.
**Step 3:** Verify: `./.venv/bin/python -c "import jwt, cryptography, h2, httpx; print('ok')"` → `ok`.
**Step 4: Commit** `git add backend/requirements.txt && git commit -m "chore: add PyJWT, cryptography, h2 for phase 2"`

---

## Task 2: Password hashing + JWT tokens (`auth.py`, TDD)

**Files:** Rewrite `backend/app/auth.py`; Test `backend/tests/test_auth.py`

**Step 1: Failing tests** (`backend/tests/test_auth.py`):
```python
import time, pytest
from app.auth import hash_password, verify_password, create_access_token, decode_token

def test_hash_verify_roundtrip():
    h = hash_password("s3cret")
    assert h.startswith("pbkdf2$")
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)

def test_verify_bad_stored_is_false():
    assert not verify_password("x", "not-a-valid-hash")

def test_token_roundtrip():
    import time
    now = int(time.time())  # present time so exp is in the future (decode verifies exp)
    tok = create_access_token("admin", "admin", now=now)
    claims = decode_token(tok)
    assert claims["sub"] == "admin" and claims["role"] == "admin"

def test_expired_token_raises():
    tok = create_access_token("admin", "admin", now=1)  # exp far in the past
    with pytest.raises(Exception):
        decode_token(tok)
```

**Step 2: Run** `./.venv/bin/pytest tests/test_auth.py -v` → FAIL.

**Step 3: Implement** `backend/app/auth.py`:
```python
"""Auth: pbkdf2 password hashing + PyJWT HS256 access tokens + FastAPI deps."""
import hashlib
import os
import secrets
import time

import jwt
from fastapi import Depends, Header, HTTPException

JWT_SECRET = os.environ.get("RMON_JWT_SECRET", "dev-insecure-secret-change-me")
JWT_ALG = "HS256"
TOKEN_TTL_SECONDS = 12 * 3600
_PBKDF2_ITERS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERS)
    return f"pbkdf2${_PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt_hex), int(iters))
        return secrets.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def create_access_token(username: str, role: str, *, now: int | None = None) -> str:
    iat = int(time.time()) if now is None else now
    payload = {"sub": username, "role": role, "iat": iat, "exp": iat + TOKEN_TTL_SECONDS}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> dict:
    """Decode + verify signature and expiry. Raises on invalid/expired."""
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = decode_token(authorization.split(" ", 1)[1])
    except Exception:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return {"username": claims["sub"], "role": claims["role"]}


def require_role(*roles: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="insufficient role")
        return user
    return dep
```

**Step 4: Run** the test → PASS. **Step 5: Commit** `git commit -am "feat: pbkdf2 hashing + jwt tokens + auth deps"`

---

## Task 3: DB users, device tokens, alert dedup (`db.py`, TDD)

**Files:** Modify `backend/app/db.py`; Test `backend/tests/test_db_phase2.py`

**Step 1: Failing tests** (`backend/tests/test_db_phase2.py`):
```python
from app.db import Database

def _db(tmp_path):
    d = Database(tmp_path / "t.db"); d.init_schema(); return d

def test_create_and_get_user(tmp_path):
    d = _db(tmp_path)
    d.create_user(username="admin", password_hash="H", role="admin")
    u = d.get_user("admin")
    assert u["role"] == "admin" and u["password_hash"] == "H"
    assert d.get_user("nope") is None

def test_seed_default_users_only_when_empty(tmp_path):
    d = _db(tmp_path)
    d.seed_default_users(lambda pw: "hash:" + pw)
    assert d.get_user("admin")["role"] == "admin"
    assert d.get_user("viewer")["role"] == "viewer"
    # second call must not error or duplicate
    d.seed_default_users(lambda pw: "DIFFERENT")
    assert d.get_user("admin")["password_hash"] == "hash:admin123"

def test_device_tokens(tmp_path):
    d = _db(tmp_path)
    d.add_device_token("abc123", now="2026-08-19T00:00:00Z")
    d.add_device_token("abc123", now="2026-08-19T00:01:00Z")  # idempotent
    assert d.list_device_tokens() == ["abc123"]

def test_unnotified_criticals_and_mark(tmp_path):
    d = _db(tmp_path)
    aid = d.upsert_alert(device_id="SW-03", condition_key="SW-03:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    assert [a["alert_id"] for a in d.unnotified_critical_alerts()] == [aid]
    d.mark_notified(aid)
    assert d.unnotified_critical_alerts() == []
```

**Step 2: Run** `./.venv/bin/pytest tests/test_db_phase2.py -v` → FAIL.

**Step 3: Implement** — in `backend/app/db.py`:

3a. In `init_schema`, add to the executescript: a `device_tokens` table, and add `notified INTEGER NOT NULL DEFAULT 0` to the `alerts` table definition. Then AFTER `executescript`, add a tolerant migration for pre-existing DBs:
```python
        # migration: add alerts.notified if an older DB predates it
        try:
            self.conn.execute("ALTER TABLE alerts ADD COLUMN notified INTEGER NOT NULL DEFAULT 0")
            self.conn.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
```
Add the new table to the executescript string:
```sql
            CREATE TABLE IF NOT EXISTS device_tokens (
                token TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            );
```
And add `notified INTEGER NOT NULL DEFAULT 0` as the last column of the `alerts` CREATE TABLE.

3b. Add methods (all lock-guarded like the existing ones; `seed_default_users` must NOT hold the lock while calling `create_user` — avoid re-entrant deadlock):
```python
    def get_user(self, username: str):
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM system_users WHERE username=?", (username,)).fetchone()
            return dict(row) if row else None

    def create_user(self, *, username: str, password_hash: str, role: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO system_users(user_id,username,password_hash,role)"
                " VALUES(?,?,?,?)", (f"USR-{username}", username, password_hash, role))
            self.conn.commit()

    def seed_default_users(self, hasher) -> None:
        with self._lock:
            count = self.conn.execute("SELECT COUNT(*) FROM system_users").fetchone()[0]
        if count:
            return
        self.create_user(username="admin", password_hash=hasher("admin123"), role="admin")
        self.create_user(username="viewer", password_hash=hasher("viewer123"), role="viewer")

    def add_device_token(self, token: str, now: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO device_tokens(token,created_at) VALUES(?,?)",
                (token, now))
            self.conn.commit()

    def list_device_tokens(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self.conn.execute(
                "SELECT token FROM device_tokens").fetchall()]

    def unnotified_critical_alerts(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM alerts WHERE severity_level='CRITICAL'"
                " AND status='OPEN' AND notified=0").fetchall()
            return [dict(r) for r in rows]

    def mark_notified(self, alert_id: str) -> None:
        with self._lock:
            self.conn.execute("UPDATE alerts SET notified=1 WHERE alert_id=?", (alert_id,))
            self.conn.commit()
```

**Step 4: Run** the test → PASS. Also run the full suite to confirm no regression: `./.venv/bin/pytest -q`.
**Step 5: Commit** `git commit -am "feat: db users, device tokens, alert notified dedup"`

---

## Task 4: Login + protected routes + RBAC (`main.py`, TDD)

**Files:** Modify `backend/app/main.py`, `backend/app/schemas.py`; Test `backend/tests/test_auth_api.py`

**Step 1: Failing tests** (`backend/tests/test_auth_api.py`):
```python
from fastapi.testclient import TestClient
from app.main import create_app

def _client(tmp_path):
    app = create_app(start_poller=False, db_path=str(tmp_path / "t.db"))
    return app, TestClient(app)

def _login(client, u, p):
    return client.post("/auth/login", json={"username": u, "password": p})

def test_login_success_and_me(tmp_path):
    _, c = _client(tmp_path)
    r = _login(c, "admin", "admin123")
    assert r.status_code == 200
    tok = r.json()["access_token"]; assert r.json()["role"] == "admin"
    me = c.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.json()["username"] == "admin"

def test_login_bad_credentials(tmp_path):
    _, c = _client(tmp_path)
    assert _login(c, "admin", "wrong").status_code == 401

def test_devices_requires_auth(tmp_path):
    _, c = _client(tmp_path)
    assert c.get("/devices").status_code == 401
    tok = _login(c, "viewer", "viewer123").json()["access_token"]
    assert c.get("/devices", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

def test_health_is_public(tmp_path):
    _, c = _client(tmp_path)
    assert c.get("/health").status_code == 200

def test_rbac_viewer_cannot_ack_admin_can(tmp_path):
    app, c = _client(tmp_path)
    app.state.db.upsert_alert(device_id="SW-01", condition_key="k",
        fault_title="t", fault_description="d", severity_level="CRITICAL",
        now="2026-08-19T00:00:00Z")
    aid = app.state.db.list_alerts(hours=48, now="x")[0]["alert_id"]
    vtok = _login(c, "viewer", "viewer123").json()["access_token"]
    assert c.post(f"/alerts/{aid}/ack", headers={"Authorization": f"Bearer {vtok}"}).status_code == 403
    atok = _login(c, "admin", "admin123").json()["access_token"]
    r = c.post(f"/alerts/{aid}/ack", headers={"Authorization": f"Bearer {atok}"})
    assert r.status_code == 200
    assert r.json()["acknowledgment_status"] == "Acknowledged by admin"
```

**Step 2: Run** `./.venv/bin/pytest tests/test_auth_api.py -v` → FAIL.

**Step 3: Implement:**
3a. `backend/app/schemas.py` — add:
```python
class LoginRequest(BaseModel):
    username: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    role: str
    username: str

class DeviceTokenRequest(BaseModel):
    token: str
```
3b. `backend/app/main.py`:
- Import: `from app.auth import current_user, require_role, create_access_token, verify_password, hash_password` and the new schemas.
- After `db.init_schema()` in `create_app`, seed users: `db.seed_default_users(hash_password)`.
- Add routes:
```python
    @app.post("/auth/login", response_model=TokenResponse)
    def login(body: LoginRequest):
        user = app.state.db.get_user(body.username)
        if not user or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="bad credentials")
        token = create_access_token(user["username"], user["role"])
        return {"access_token": token, "token_type": "bearer",
                "role": user["role"], "username": user["username"]}

    @app.get("/auth/me")
    def me(user: dict = Depends(current_user)):
        return user

    @app.post("/apns/register")
    def register_token(body: DeviceTokenRequest, user: dict = Depends(current_user)):
        app.state.db.add_device_token(body.token, now=iso_utc(time.time()))
        return {"status": "registered"}
```
- Add `user: dict = Depends(current_user)` to `/devices`, `/telemetry/{device_id}`, `/telemetry/{device_id}/history`, `/alerts`.
- Change ack to require admin + record username:
```python
    @app.post("/alerts/{alert_id}/ack", response_model=Alert)
    def ack(alert_id: str, user: dict = Depends(require_role("admin"))):
        row = app.state.db.acknowledge(alert_id, by=user["username"])
        if row is None:
            raise HTTPException(status_code=404, detail="alert not found")
        return _to_alert(row)
```
(Keep CORS permissive so the iOS app can call. `HTTPException`, `Depends` already imported — add if missing.)

**Step 4: Run** `./.venv/bin/pytest tests/test_auth_api.py -v` → PASS, then full suite `./.venv/bin/pytest -q` (update any Phase-1 API test that now needs an auth header — e.g. the existing `test_api.py` device/telemetry/alert calls: add an admin bearer token helper, since those endpoints are now protected). Fix those Phase-1 tests to log in first.
**Step 5: Commit** `git commit -am "feat: login, protected routes, rbac ack"`

---

## Task 5: APNs notifier (`notifier.py`, TDD)

**Files:** Rewrite `backend/app/notifier.py`; Modify `backend/app/main.py` (poll cycle); Test `backend/tests/test_notifier.py`

**Step 1: Failing tests** (`backend/tests/test_notifier.py`):
```python
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from app import notifier

ALERT = {"alert_id": "ALT-1", "device_id": "SW-03",
         "fault_description": "Port 2 down", "severity_level": "CRITICAL"}

def _test_cfg():
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return {"key": pem, "key_id": "KID123", "team_id": "TEAM123",
            "topic": "com.soonnies.RMONDashboard", "env": "sandbox"}, key

def test_build_payload_shape():
    p = notifier.build_payload(ALERT)
    assert p["aps"]["alert"]["title"] == "CRITICAL FAULT"
    assert p["aps"]["alert"]["body"] == "Port 2 down"
    assert p["alert_id"] == "ALT-1" and p["device_id"] == "SW-03"

def test_auth_jwt_is_es256_with_kid(monkeypatch):
    cfg, key = _test_cfg()
    monkeypatch.setattr(notifier, "_token_cache", {"jwt": None, "iat": 0})
    tok = notifier._auth_jwt(cfg, now=1000)
    header = jwt.get_unverified_header(tok)
    assert header["alg"] == "ES256" and header["kid"] == "KID123"
    claims = jwt.decode(tok, key.public_key(), algorithms=["ES256"],
                        options={"verify_exp": False})
    assert claims["iss"] == "TEAM123" and claims["iat"] == 1000

def test_send_push_noop_when_unconfigured():
    # cfg=None and no env -> returns without error, makes no request
    calls = []
    class FakeClient:
        def post(self, *a, **k): calls.append((a, k))
        def close(self): pass
    notifier.send_push(ALERT, tokens=["t"], cfg=None, client=FakeClient())
    assert calls == []

def test_send_push_posts_per_token():
    cfg, _ = _test_cfg()
    calls = []
    class FakeClient:
        def post(self, url, json=None, headers=None):
            calls.append((url, json, headers))
        def close(self): pass
    notifier.send_push(ALERT, tokens=["tokA", "tokB"], cfg=cfg,
                       client=FakeClient(), now=1000)
    assert len(calls) == 2
    assert calls[0][0] == "https://api.sandbox.push.apple.com/3/device/tokA"
    assert calls[0][2]["apns-topic"] == "com.soonnies.RMONDashboard"
    assert calls[0][2]["authorization"].startswith("bearer ")
    assert calls[0][1]["aps"]["alert"]["title"] == "CRITICAL FAULT"
```

**Step 2: Run** `./.venv/bin/pytest tests/test_notifier.py -v` → FAIL.

**Step 3: Implement** `backend/app/notifier.py`:
```python
"""APNs push sender (token-based .p8 auth). No-op when unconfigured."""
import os
import time

import httpx
import jwt

_token_cache = {"jwt": None, "iat": 0}


def _config():
    """Read APNs config from env; None if not fully configured."""
    path = os.environ.get("APNS_KEY_PATH")
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            key = f.read()
        return {"key": key, "key_id": os.environ["APNS_KEY_ID"],
                "team_id": os.environ["APNS_TEAM_ID"], "topic": os.environ["APNS_TOPIC"],
                "env": os.environ.get("APNS_ENV", "sandbox")}
    except KeyError:
        return None


def _auth_jwt(cfg, now):
    if _token_cache["jwt"] and now - _token_cache["iat"] < 3000:
        return _token_cache["jwt"]
    tok = jwt.encode({"iss": cfg["team_id"], "iat": now}, cfg["key"],
                     algorithm="ES256", headers={"kid": cfg["key_id"]})
    _token_cache.update(jwt=tok, iat=now)
    return tok


def build_payload(alert: dict) -> dict:
    return {"aps": {"alert": {"title": "CRITICAL FAULT",
                              "body": alert["fault_description"]}, "sound": "default"},
            "alert_id": alert["alert_id"], "device_id": alert["device_id"]}


def send_push(alert: dict, *, tokens=None, cfg=None, client=None, now=None) -> None:
    """Push one alert to each device token. No-op if APNs is not configured."""
    if cfg is None:
        cfg = _config()
    if cfg is None:
        return
    now = int(time.time()) if now is None else now
    tokens = tokens or []
    host = "api.sandbox.push.apple.com" if cfg["env"] == "sandbox" else "api.push.apple.com"
    auth = _auth_jwt(cfg, now)
    payload = build_payload(alert)
    headers = {"authorization": f"bearer {auth}", "apns-topic": cfg["topic"],
               "apns-push-type": "alert", "apns-priority": "10"}
    owns = client is None
    client = client or httpx.Client(http2=True, timeout=10)
    try:
        for t in tokens:
            client.post(f"https://{host}/3/device/{t}", json=payload, headers=headers)
    finally:
        if owns:
            client.close()
```

**Step 4:** Wire dedup into the poll cycle — in `backend/app/main.py` `_poll_cycle`, REPLACE the current notifier loop (which scanned all open criticals every tick) with:
```python
    # Phase-2: push each NEW critical alert exactly once (deduped by alerts.notified)
    tokens = db.list_device_tokens()
    for row in db.unnotified_critical_alerts():
        try:
            send_push(row, tokens=tokens)
        except Exception:
            pass
        db.mark_notified(row["alert_id"])
```

**Step 5: Run** `./.venv/bin/pytest tests/test_notifier.py -v` → PASS; then full suite `./.venv/bin/pytest -q`.
**Step 6: Commit** `git commit -am "feat: apns push sender + per-alert dedup in poll cycle"`

---

## Task 6: Repoint the iOS type-check harness to the Xcode app

**Files:** `ios/typecheck/Sources/RMONCore` (symlink), `ios/typecheck/Package.swift`

**Step 1:** Repoint the symlink from the `.swiftpm` to the Xcode source folder:
```bash
cd /Users/elvising/FYP/ios/typecheck
rm -f Sources/RMONCore
ln -s ../../RMONDashboard/RMONDashboard Sources/RMONCore
```
**Step 2:** In `ios/typecheck/Package.swift`, update the RMONCore target's `exclude` to the Xcode layout:
```swift
        .target(name: "RMONCore", path: "Sources/RMONCore",
                exclude: ["RMONDashboardApp.swift", "Assets.xcassets"]),
```
(Exclude the @main entry and the asset catalog. Add `"AppDelegate.swift"` to the exclude list ONLY if it fails to compile on macOS despite guards — prefer guarding it so it stays checked.)
**Step 3:** `cd /Users/elvising/FYP/ios/typecheck && rm -rf .build && swift build && swift run RMONChecks`
Expected: `Build complete!` and `ALL CHECKS PASSED`.
**Step 4: Commit** `git commit -am "chore(ios): point typecheck harness at the Xcode app sources"`

---

## Task 7: iOS auth — login, Keychain token, RBAC UI

**Files (in `ios/RMONDashboard/RMONDashboard/`):** Create `AuthStore.swift`, `LoginView.swift`; Modify `APIClient.swift`, `AppModel.swift`, `RootTabView.swift`, `AlertsView.swift`, `CriticalAlertPanel.swift`.

**Design (verify each step with `swift build` in `ios/typecheck`):**
- `AuthStore.swift`: an `ObservableObject` holding `token`, `role`, `username`, `isAuthenticated`. Persist the token in the **Keychain** (a small `KeychainHelper` with `save/read/delete` via `Security` framework — `SecItemAdd`/`SecItemCopyMatching`). `login(username:password:)` async calls `POST /auth/login` (add a `login` method to a lightweight auth client or `LiveDataSource`), stores token+role; `logout()` clears Keychain + state.
- `APIClient.swift`: `LiveDataSource` gains a `token: String?`; the private `get`/POST helpers add `request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")` when present. Add `func login(username:password:) async throws -> TokenResponse` and a `TokenResponse` Codable (`access_token`, `token_type`, `role`, `username`). Add `func registerAPNsToken(_:) async throws` → `POST /apns/register`.
- `AppModel.swift`: hold an `AuthStore` (or `role`/`token`); `LiveDataSource` is built with the current token; expose `var canAcknowledge: Bool { role == "admin" }`.
- `RootTabView.swift` (or the App entry): if `!auth.isAuthenticated`, show `LoginView`; else the TabView. Add a logout control and show the role in a header.
- `AlertsView.swift` + `CriticalAlertPanel.swift`: hide/disable the **Acknowledge** button when `!canAcknowledge` (viewer).
- Keep **Mock mode working without auth** (Mock bypasses login — or auto-authenticate a fake "admin" in Mock so the demo still runs offline). Document which.

**Verify:** `cd ios/typecheck && swift build` clean; `swift run RMONChecks` still passes. Add a tiny check to `Checks.swift` decoding a `TokenResponse` sample JSON.
**Commit** `git commit -am "feat(ios): login gate, keychain token, rbac-gated acknowledge"`

---

## Task 8: iOS APNs registration (`AppDelegate`)

**Files (in `ios/RMONDashboard/RMONDashboard/`):** Create `AppDelegate.swift`, `RMONDashboard.entitlements`; Modify `RMONDashboardApp.swift`.

**Design:**
- `AppDelegate.swift` (all UIKit/UserNotifications code `#if canImport(UIKit)`-guarded so the macOS harness compiles it out):
  - `class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate`.
  - `didFinishLaunchingWithOptions`: set `UNUserNotificationCenter.current().delegate = self`; request authorization `[.alert, .sound, .badge]`; on grant, `UIApplication.shared.registerForRemoteNotifications()`.
  - `didRegisterForRemoteNotificationsWithDeviceToken`: hex-encode the token, hand it to the app (e.g. post a `Notification` or call into a shared token sink) so `AppModel`/`AuthStore` can `POST /apns/register` once authenticated.
  - `didFailToRegisterForRemoteNotificationsWithError`: log.
  - `userNotificationCenter(_:willPresent:withCompletionHandler:)`: present with `[.banner, .sound]` so foreground pushes show.
- `RMONDashboardApp.swift`: add `@UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate`.
- `RMONDashboard.entitlements`: `aps-environment` = `development`. (You will also add the capability in Xcode — Task 9.)

**Verify:** `cd ios/typecheck && swift build` clean (the guarded AppDelegate compiles out on macOS; if it can't, add `AppDelegate.swift` to the harness `exclude`). `swift run RMONChecks` passes.
**Commit** `git commit -am "feat(ios): apns registration via AppDelegate + entitlements"`

---

## Task 9: Xcode capability + Simulator push test (USER-DRIVEN, documented)

**Files:** `docs/plans/phase2-xcode-steps.md` (create — a checklist for the user)

Write a short checklist the user follows in Xcode (agent cannot do these):
1. Target ▸ **Signing & Capabilities** ▸ select your **Team**; confirm bundle id `com.soonnies.RMONDashboard`.
2. **+ Capability ▸ Push Notifications** (creates/links the `aps-environment` entitlement). Optionally **+ Background Modes ▸ Remote notifications**.
3. In the Apple Developer portal: ensure the App ID has **Push Notifications** enabled; create an **APNs Auth Key** (`.p8`), note **Key ID** + **Team ID**.
4. Put the `.p8` in `backend/secrets/`; export env before running the backend:
   ```bash
   export APNS_KEY_PATH=backend/secrets/AuthKey_XXXXX.p8
   export APNS_KEY_ID=XXXXXXX APNS_TEAM_ID=YYYYYYY APNS_TOPIC=com.soonnies.RMONDashboard APNS_ENV=sandbox
   export RMON_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
   ```
5. **Simulator push UI test** (no real APNs): with the app running, create `push.json`:
   ```json
   { "aps": { "alert": { "title": "CRITICAL FAULT", "body": "Port 2 (ENI 2) Offline" }, "sound": "default" }, "alert_id": "ALT-9042", "device_id": "SW-03" }
   ```
   then `xcrun simctl push booted com.soonnies.RMONDashboard push.json` → banner appears.
6. **Physical device (later):** run on the iPhone, confirm it registers (backend `/apns/register` hit), induce a real critical fault (stop a device's snmpd / unreachable IP), and confirm the push arrives from the backend→Apple path.

**Commit** `git add docs/plans/phase2-xcode-steps.md && git commit -m "docs: phase 2 xcode capability + simulator push steps"`

---

## Task 10: Update `.gitignore`, README, secrets dir

**Files:** `.gitignore`, `README.md`, create `backend/secrets/.gitkeep`

- `.gitignore`: add `backend/secrets/*` (but keep `!backend/secrets/.gitkeep`), `*.p8`, and `push.json`.
- `README.md`: document login (default users `admin`/`admin123`, `viewer`/`viewer123` — note "change for production"), the auth env var, and the APNs env vars + Simulator/device push testing (link the xcode-steps doc).
- **Commit** `git commit -am "chore: gitignore secrets, document phase 2 auth + apns"`

---

## Notes for the executor
- **TDD:** Tasks 2–5 are strict red→green→commit with full code. Tasks 6–8 are compile-gated via `ios/typecheck`. Task 9 is user-driven.
- **Regression:** Task 4 makes data endpoints require auth — you MUST update the existing Phase-1 `tests/test_api.py` to authenticate first, or those tests will 401. Do it as part of Task 4.
- **No secrets in git.** The `.p8` and any real Key/Team IDs stay in env / `backend/secrets/` only.
- **APNs unconfigured = no-op:** never let a missing `.p8` crash the poller or the app.
