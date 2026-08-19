from app.notifier import send_push


def test_send_push_is_noop():
    assert send_push({"alert_id": "ALT-1", "severity_level": "CRITICAL"}) is None
