from app.notifier import send_push
from app.auth import current_user


def test_send_push_is_noop():
    assert send_push({"alert_id": "ALT-1", "severity_level": "CRITICAL"}) is None


def test_current_user_pass_through():
    u = current_user()
    assert u["username"] == "SuperAdmin"
    assert u["role"] == "admin"
