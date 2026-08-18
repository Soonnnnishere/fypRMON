import os
import pytest
from app.monitors.snmp import poll_interface

HOST = os.environ.get("SNMP_TEST_HOST")


@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_poll_returns_counters():
    r = poll_interface(HOST, community="public", if_index=1)
    assert "in_octets" in r and "out_octets" in r
    assert r["oper_status"] in ("up", "down")
