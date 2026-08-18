import pytest
from app.monitors.icmp import ping_host


def _unprivileged_ping_blocked() -> bool:
    """Return True if an unprivileged ICMP ping cannot run on this machine."""
    from icmplib import ping
    from icmplib.exceptions import SocketPermissionError

    try:
        ping("127.0.0.1", count=1, timeout=1, privileged=False)
        return False
    except SocketPermissionError:
        return True


@pytest.mark.skipif(
    _unprivileged_ping_blocked(),
    reason="unprivileged ICMP ping requires elevated privileges on this machine",
)
def test_ping_localhost_up():
    r = ping_host("127.0.0.1", count=2, timeout=1)
    assert r["reachable"] is True
    assert r["packet_loss"] == 0.0
    assert r["rtt_ms"] >= 0.0


def test_ping_unroutable_down():
    r = ping_host("192.0.2.1", count=1, timeout=1)  # TEST-NET-1, unreachable
    assert r["reachable"] is False
