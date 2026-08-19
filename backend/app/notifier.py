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
