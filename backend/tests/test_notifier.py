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
