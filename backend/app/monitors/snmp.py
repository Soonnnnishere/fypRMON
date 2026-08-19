import asyncio

from pysnmp.hlapi.asyncio import (
    getCmd, SnmpEngine, UsmUserData, UdpTransportTarget, ContextData,
    ObjectType, ObjectIdentity,
    usmHMACSHAAuthProtocol, usmHMACMD5AuthProtocol,
    usmAesCfb128Protocol, usmDESPrivProtocol,
)

_AUTH = {"SHA": usmHMACSHAAuthProtocol, "MD5": usmHMACMD5AuthProtocol}
_PRIV = {"AES": usmAesCfb128Protocol, "DES": usmDESPrivProtocol}

_OIDS = {
    "in_octets": "1.3.6.1.2.1.2.2.1.10",
    "out_octets": "1.3.6.1.2.1.2.2.1.16",
    "in_pkts": "1.3.6.1.2.1.2.2.1.11",
    "out_pkts": "1.3.6.1.2.1.2.2.1.17",
    "oper_status": "1.3.6.1.2.1.2.2.1.8",
}

# NOTE: do NOT hoist this to a module-level shared engine. poll_interface
# runs asyncio.run(_get(...)), which creates a brand-new event loop on every
# call; a SnmpEngine instantiated once at import time binds its asyncio
# transport/dispatcher to the first loop and then hangs on every subsequent
# call (verified live: >120s hang, even on the first call in one run). A
# fresh SnmpEngine() per call is required — the OID batching (one getCmd
# call instead of five) is the actual efficiency win and is unaffected.


def build_user_data(snmp):
    """SNMPv3 authPriv credentials from an SNMPConfig-like object."""
    return UsmUserData(
        snmp.username, snmp.auth_password, snmp.priv_password,
        authProtocol=_AUTH[snmp.auth_protocol],
        privProtocol=_PRIV[snmp.priv_protocol],
    )


async def _get(host, port, user_data, if_index):
    keys = list(_OIDS.keys())
    objtypes = [
        ObjectType(ObjectIdentity(f"{_OIDS[key]}.{if_index}")) for key in keys
    ]
    errI, errS, errIdx, binds = await getCmd(
        SnmpEngine(), user_data,
        UdpTransportTarget((host, port)), ContextData(),
        *objtypes)
    if errI or errS:
        raise RuntimeError(f"SNMP error: {errI or errS}")
    # SNMP GetRequest/Response preserves varBind order (RFC 1905 4.2.1), so
    # the response varBinds line up positionally with the requested OIDs.
    out = {key: int(bind[1]) for key, bind in zip(keys, binds)}
    out["oper_status"] = "up" if out["oper_status"] == 1 else "down"
    return out


def poll_interface(host, *, snmp, if_index, port=161) -> dict:
    return asyncio.run(_get(host, port, build_user_data(snmp), if_index))
