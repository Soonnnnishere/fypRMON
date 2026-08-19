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
    async def fake_getcmd(engine, user, target, ctx, objtype):
        return (None, None, 0, [(objtype, 1)])   # every OID -> 1 -> oper_status "up"
    monkeypatch.setattr(snmpmod, "getCmd", fake_getcmd)
    r = poll_interface("127.0.0.1", snmp=_cfg(), if_index=2, port=161)
    for k in ("in_octets","out_octets","in_pkts","out_pkts","oper_status"):
        assert k in r
    assert r["oper_status"] == "up"

HOST = os.environ.get("SNMP_TEST_HOST")
@pytest.mark.skipif(not HOST, reason="set SNMP_TEST_HOST to run")
def test_live_v3():
    r = poll_interface(HOST, snmp=_cfg(), if_index=2)
    assert r["oper_status"] in ("up","down")
