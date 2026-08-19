import os, pytest
from types import SimpleNamespace
from app.monitors import snmp as snmpmod
from app.monitors.snmp import build_user_data, poll_interface
from pysnmp.hlapi.asyncio import usmHMACSHAAuthProtocol, usmAesCfb128Protocol

def _cfg():
    return SimpleNamespace(version="3", username="rmon_admin",
        auth_protocol="SHA", auth_password="fyp12345",
        priv_protocol="AES", priv_password="fyp12345",
        security_level="authPriv", port=161)

def test_build_user_data_maps_sha_aes():
    u = build_user_data(_cfg())
    assert u.authProtocol == usmHMACSHAAuthProtocol
    assert u.privProtocol == usmAesCfb128Protocol

def test_build_user_data_unknown_protocol_raises():
    c = _cfg(); c.auth_protocol = "NOPE"
    with pytest.raises(KeyError):
        build_user_data(c)

def test_poll_interface_maps_fields(monkeypatch):
    calls = {"n": 0}
    async def fake_getcmd(engine, user, target, ctx, *objtypes):
        calls["n"] += 1
        # every OID -> 1 -> oper_status "up"; varBinds returned in the same
        # order as the ObjectTypes passed in (single batched GET request).
        return (None, None, 0, [(ot, 1) for ot in objtypes])
    monkeypatch.setattr(snmpmod, "getCmd", fake_getcmd)
    r = poll_interface("127.0.0.1", snmp=_cfg(), if_index=2, port=161)
    for k in ("in_octets","out_octets","in_pkts","out_pkts","oper_status"):
        assert k in r
    assert r["oper_status"] == "up"
    assert calls["n"] == 1   # single round-trip, not one per OID

def test_poll_interface_oper_status_down(monkeypatch):
    # _OIDS is polled in a fixed insertion order (in_octets, out_octets,
    # in_pkts, out_pkts, oper_status); a single getCmd call is issued with
    # all 5 ObjectTypes and the varBinds come back in that same order.
    oid_order = list(snmpmod._OIDS)
    assert oid_order[-1] == "oper_status"
    async def fake_getcmd(engine, user, target, ctx, *objtypes):
        assert len(objtypes) == 5
        values = [2 if key == "oper_status" else 0 for key in oid_order]
        return (None, None, 0, list(zip(objtypes, values)))
    monkeypatch.setattr(snmpmod, "getCmd", fake_getcmd)
    r = poll_interface("127.0.0.1", snmp=_cfg(), if_index=2, port=161)
    assert r["oper_status"] == "down"

def test_poll_interface_raises_on_snmp_error(monkeypatch):
    async def fake_getcmd(engine, user, target, ctx, *objtypes):
        return ("no response from host", None, 0, [])
    monkeypatch.setattr(snmpmod, "getCmd", fake_getcmd)
    with pytest.raises(RuntimeError):
        poll_interface("127.0.0.1", snmp=_cfg(), if_index=2, port=161)

HOST = os.environ.get("SNMP_TEST_HOST")
@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_live_v3():
    r = poll_interface(HOST, snmp=_cfg(), if_index=2)
    assert r["oper_status"] in ("up","down")
