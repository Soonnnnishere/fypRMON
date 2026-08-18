import os
import pytest
from app.monitors.snmp import poll_interface

HOST = os.environ.get("SNMP_TEST_HOST")


@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_poll_returns_counters():
    r = poll_interface(HOST, community="public", if_index=1)
    assert "in_octets" in r and "out_octets" in r
    assert r["oper_status"] in ("up", "down")


def _make_fake_get_cmd(value):
    async def fake_get_cmd(*args, **kwargs):
        # Mirrors pysnmp's getCmd return shape: (errorIndication, errorStatus,
        # errorIndex, varBinds), where varBinds[0][1] is the value object.
        return (None, None, 0, [("oid", value)])

    return fake_get_cmd


@pytest.mark.parametrize("raw_status,expected_status", [(1, "up"), (2, "down")])
def test_poll_interface_maps_fields(monkeypatch, raw_status, expected_status):
    monkeypatch.setattr(
        "app.monitors.snmp.getCmd", _make_fake_get_cmd(raw_status)
    )
    result = poll_interface("127.0.0.1")
    assert set(result.keys()) == {
        "in_octets",
        "out_octets",
        "in_pkts",
        "out_pkts",
        "oper_status",
    }
    assert result["oper_status"] == expected_status


def test_poll_interface_raises_on_snmp_error(monkeypatch):
    async def fake_get_cmd(*args, **kwargs):
        return ("some snmp error", None, 0, [("oid", 0)])

    monkeypatch.setattr("app.monitors.snmp.getCmd", fake_get_cmd)
    with pytest.raises(RuntimeError):
        poll_interface("127.0.0.1")
