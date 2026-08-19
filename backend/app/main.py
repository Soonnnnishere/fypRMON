import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.auth import create_access_token, current_user, hash_password, require_role, verify_password
from app.config import load_config
from app.db import Database
from app.notifier import send_push
from app.poller import tick
from app.schemas import (
    Alert,
    DeviceStatus,
    DeviceTokenRequest,
    LoginRequest,
    Telemetry,
    TelemetryHistory,
    TokenResponse,
)
from app.state import StateStore
from app.timeutil import iso_utc


def _to_alert(row: dict) -> dict:
    return {
        "alert_id": row["alert_id"],
        "device_id": row["device_id"],
        "fault_title": row["fault_title"],
        "fault_description": row["fault_description"],
        "severity_level": row["severity_level"],
        "timestamp": row["updated_at"],
        "acknowledgment_status": row["acknowledgment_status"],
    }


def _poll_cycle(config, state, db):
    now = time.time()
    for dev in config.devices:
        try:
            tick(dev, state, db, now, config.settings)
        except Exception:
            pass  # one bad device must not kill the cycle
    db.prune_resolved_alerts(iso_utc(now))
    # Phase-2: push each NEW critical alert exactly once (deduped by alerts.notified)
    tokens = db.list_device_tokens()
    for row in db.unnotified_critical_alerts():
        try:
            send_push(row, tokens=tokens)
        except Exception:
            pass
        db.mark_notified(row["alert_id"])


@asynccontextmanager
async def _lifespan(app: FastAPI):
    yield
    # Shut down the background scheduler (if one was started) so its thread
    # doesn't leak on app shutdown / repeated app creation.
    sched = getattr(app.state, "scheduler", None)
    if sched is not None:
        sched.shutdown(wait=False)


def create_app(*, start_poller=True, db_path="rmon.db", config_path=None) -> FastAPI:
    app = FastAPI(lifespan=_lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if config_path is not None:
        resolved_config_path = config_path
    else:
        default_path = Path(__file__).parent / "devices.yaml"
        if not default_path.exists():
            default_path = Path(__file__).parent / "devices.example.yaml"
        resolved_config_path = default_path
    config = load_config(resolved_config_path)
    db = Database(db_path)
    db.init_schema()
    db.seed_default_users(hash_password)
    state = StateStore()

    app.state.config = config
    app.state.db = db
    app.state.state = state

    @app.get("/health")
    def health():
        return {"status": "ok"}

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

    @app.get("/devices", response_model=list[DeviceStatus])
    def list_devices(user: dict = Depends(current_user)):
        result = []
        for d in config.devices:
            latest = state.get_latest(d.device_id) or {}
            result.append({
                "device_id": d.device_id,
                "name": d.name,
                "ip": d.ip_address,
                "location": d.location,
                "icon": d.icon,
                "status": latest.get("status", "OFFLINE"),
            })
        return result

    @app.get("/telemetry/{device_id}", response_model=Telemetry)
    def get_telemetry(device_id: str, user: dict = Depends(current_user)):
        latest = state.get_latest(device_id)
        if latest is None:
            raise HTTPException(404, "no telemetry yet")
        return latest

    @app.get("/telemetry/{device_id}/history", response_model=TelemetryHistory)
    def get_telemetry_history(device_id: str, window: int = 60, user: dict = Depends(current_user)):
        samples = state.get_history(device_id, window)
        return {"device_id": device_id, "window": window, "samples": samples}

    @app.get("/alerts", response_model=list[Alert])
    def list_alerts(hours: int = 48, user: dict = Depends(current_user)):
        return [_to_alert(r) for r in db.list_alerts(hours=hours, now=iso_utc(time.time()))]

    @app.post("/alerts/{alert_id}/ack", response_model=Alert)
    def ack_alert(alert_id: str, user: dict = Depends(require_role("admin"))):
        row = db.acknowledge(alert_id, by=user["username"])
        if row is None:
            raise HTTPException(404)
        return _to_alert(row)

    if start_poller:
        from apscheduler.schedulers.background import BackgroundScheduler

        scheduler = BackgroundScheduler()
        scheduler.add_job(
            _poll_cycle,
            "interval",
            seconds=config.settings.polling_interval_seconds,
            args=[config, state, db],
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        app.state.scheduler = scheduler

    return app
