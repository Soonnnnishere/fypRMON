import asyncio

from pysnmp.hlapi.asyncio import (
    getCmd,
    SnmpEngine,
    CommunityData,
    UdpTransportTarget,
    ContextData,
    ObjectType,
    ObjectIdentity,
)

_OIDS = {
    "in_octets": "1.3.6.1.2.1.2.2.1.10",
    "out_octets": "1.3.6.1.2.1.2.2.1.16",
    "in_pkts": "1.3.6.1.2.1.2.2.1.11",
    "out_pkts": "1.3.6.1.2.1.2.2.1.17",
    "oper_status": "1.3.6.1.2.1.2.2.1.8",
}


async def _get(host, community, if_index):
    out = {}
    for key, base in _OIDS.items():
        errI, errS, errIdx, binds = await getCmd(
            SnmpEngine(),
            CommunityData(community, mpModel=1),
            UdpTransportTarget((host, 161)),
            ContextData(),
            ObjectType(ObjectIdentity(f"{base}.{if_index}")),
        )
        if errI or errS:
            raise RuntimeError(f"SNMP error: {errI or errS}")
        out[key] = int(binds[0][1])
    out["oper_status"] = "up" if out["oper_status"] == 1 else "down"
    return out


def poll_interface(host: str, community: str = "public", if_index: int = 1) -> dict:
    return asyncio.run(_get(host, community, if_index))
