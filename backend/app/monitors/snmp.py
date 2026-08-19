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


def build_user_data(snmp):
    """SNMPv3 authPriv credentials from an SNMPConfig-like object."""
    return UsmUserData(
        snmp.username, snmp.auth_password, snmp.priv_password,
        authProtocol=_AUTH[snmp.auth_protocol],
        privProtocol=_PRIV[snmp.priv_protocol],
    )


async def _get(host, port, user_data, if_index):
    out = {}
    for key, base in _OIDS.items():
        errI, errS, errIdx, binds = await getCmd(
            SnmpEngine(), user_data,
            UdpTransportTarget((host, port)), ContextData(),
            ObjectType(ObjectIdentity(f"{base}.{if_index}")))
        if errI or errS:
            raise RuntimeError(f"SNMP error: {errI or errS}")
        out[key] = int(binds[0][1])
    out["oper_status"] = "up" if out["oper_status"] == 1 else "down"
    return out


def poll_interface(host, *, snmp, if_index, port=161) -> dict:
    return asyncio.run(_get(host, port, build_user_data(snmp), if_index))
