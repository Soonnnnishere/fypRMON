import asyncio
import threading

from pysnmp.hlapi.asyncio import (
    getCmd, SnmpEngine, UsmUserData, UdpTransportTarget, ContextData,
    ObjectType, ObjectIdentity,
    usmHMACSHAAuthProtocol, usmHMACMD5AuthProtocol,
    usmAesCfb128Protocol, usmDESPrivProtocol,
)

_AUTH = {"SHA": usmHMACSHAAuthProtocol, "MD5": usmHMACMD5AuthProtocol}
_PRIV = {"AES": usmAesCfb128Protocol, "DES": usmDESPrivProtocol}

# 64-bit High-Capacity counters (IF-MIB ifXTable): the 32-bit ifTable octet
# counters (1.3.6.1.2.1.2.2.1.10/.16) wrap every ~38s at 900 Mbps, and each wrap
# makes curr < prev so octets_to_mbps() returns 0 -- the source of the jumpy
# 0/spike telemetry under load. HC counters (Counter64) don't wrap in practice.
# oper_status stays on the ifTable (it's a status enum, not a counter).
_OIDS = {
    "in_octets": "1.3.6.1.2.1.31.1.1.1.6",    # ifHCInOctets
    "out_octets": "1.3.6.1.2.1.31.1.1.1.10",  # ifHCOutOctets
    "in_pkts": "1.3.6.1.2.1.31.1.1.1.7",      # ifHCInUcastPkts
    "out_pkts": "1.3.6.1.2.1.31.1.1.1.11",    # ifHCOutUcastPkts
    "oper_status": "1.3.6.1.2.1.2.2.1.8",     # ifOperStatus
}

# ONE persistent asyncio loop (daemon thread) + ONE SnmpEngine PER DEVICE,
# reused across polls. History of why each piece matters:
#  * asyncio.run() per call (the original) spun up a new event loop every poll;
#    combined with uvicorn's loop it leaked and OOM-killed the process. Fix: one
#    long-lived loop for all polls.
#  * A single SHARED engine across devices leaks nothing but crosses the two
#    SNMPv3 targets' cached engine-IDs/counter reads under 1s polling -> garbage
#    deltas (alternating 3x/0). Fix: a dedicated engine per host (keyed by IP),
#    created once and reused -- no leak (reused), no crossing (1 engine = 1
#    target), no hang (same persistent loop).
_loop = None
_engines = {}
_init_lock = threading.Lock()


def _get_loop():
    global _loop
    if _loop is None:
        with _init_lock:
            if _loop is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, daemon=True,
                                 name="snmp-loop").start()
                _loop = loop
    return _loop


def build_user_data(snmp):
    """SNMPv3 authPriv credentials from an SNMPConfig-like object."""
    return UsmUserData(
        snmp.username, snmp.auth_password, snmp.priv_password,
        authProtocol=_AUTH[snmp.auth_protocol],
        privProtocol=_PRIV[snmp.priv_protocol],
    )


async def _get(host, port, user_data, if_index):
    # Runs on the persistent loop thread. One engine per host, created and
    # reused on this single long-lived loop -- serialized here (each caller
    # blocks on the future), so the dict access needs no extra lock.
    engine = _engines.get(host)
    if engine is None:
        engine = SnmpEngine()
        _engines[host] = engine
    keys = list(_OIDS.keys())
    objtypes = [
        ObjectType(ObjectIdentity(f"{_OIDS[key]}.{if_index}")) for key in keys
    ]
    errI, errS, errIdx, binds = await getCmd(
        engine, user_data,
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
    loop = _get_loop()
    fut = asyncio.run_coroutine_threadsafe(
        _get(host, port, build_user_data(snmp), if_index), loop)
    return fut.result(timeout=10)
