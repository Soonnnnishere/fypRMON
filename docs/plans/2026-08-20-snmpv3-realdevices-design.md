# SNMPv3 authPriv + Real-Device Config — Design

**Date:** 2026-08-20 · **Project:** FYP RMON Dashboard · **Root:** `/Users/elvising/FYP`

## Context
The backend was built for SNMPv2c (community string) against a flat device config, polling
`127.0.0.1`. The user has provisioned real AWS EC2 devices — a router and an OVS switch
running `snmpd` — secured with **SNMPv3 authPriv** (user `rmon_admin`, auth SHA, priv AES).
This change moves the backend to SNMPv3 authPriv and a richer nested config, and adds the
new monitoring behaviors the config implies. Verified: installed pysnmp exposes
`UsmUserData`, `usmHMACSHAAuthProtocol`, `usmAesCfb128Protocol`.

## Decisions (brainstorming)
- **Full behavior**: SNMPv3 authPriv + new schema + congestion alerts + consecutive-ICMP-
  failure offline debounce + configurable ICMP timeout.
- **Primary interface only**: poll `interfaces[0]` per device (one telemetry stream/device).
- **Git-ignore `devices.yaml`** (holds real device credentials); commit `devices.example.yaml`.
- iOS/API contract unchanged (congestion is an alert, not a telemetry field).

## Config schema (`app/config.py`, rewritten)
```
SNMPConfig(version, username, auth_protocol, auth_password, priv_protocol, priv_password,
           security_level, port=161)
Interface(port_identifier, if_index, max_capacity_mbps)
Device(device_id, name, ip_address, device_type, location, icon, snmp: SNMPConfig,
       interfaces: list[Interface])  →  .primary_interface = interfaces[0]
Settings(polling_interval_seconds=1.0, icmp_timeout_seconds=2.0,
         icmp_failure_threshold=3, congestion_threshold_percent=85.0)
Config(settings: Settings, devices: list[Device])
```
`load_config` parses nested `snmp:` / `interfaces:` / `settings:` blocks with the given defaults.

## `app/monitors/snmp.py` — SNMPv3 authPriv
`poll_interface(host, *, snmp: SNMPConfig, if_index, port=161) -> dict` builds
`UsmUserData(username, auth_password, priv_password, authProtocol=<SHA>, privProtocol=<AES>)`
and polls the same IF-MIB OIDs (ifInOctets/OutOctets/InUcast/OutUcast/OperStatus).
Maps `SHA→usmHMACSHAAuthProtocol`, `MD5→usmHMACMD5AuthProtocol`,
`AES→usmAesCfb128Protocol`, `DES→usmDESPrivProtocol`. Live poll skip-guarded in tests;
new unit test asserts the protocol mapping + authPriv `UsmUserData` construction.

## New behaviors
- **Consecutive-failure offline debounce** (`app/state.py` + `app/poller.py`): StateStore
  tracks a per-device consecutive-ICMP-failure counter (`note_reachability(id, reachable) ->
  int`; success resets to 0). Poller marks a device OFFLINE + fires CRITICAL "Device Offline"
  only when the counter ≥ `icmp_failure_threshold` (3). Prevents flapping.
- **Congestion alert** (`app/alerting.py`): `evaluate_conditions` gains `capacity_mbps` +
  `congestion_threshold_pct`; fires WARNING "Congestion" when
  `max(rx_mbps, tx_mbps) / capacity_mbps * 100 ≥ threshold` (per-direction util, correct for
  full-duplex). Existing offline rule now takes an `offline` bool (computed from the debounce)
  instead of raw `reachable`.
- **Configurable ICMP timeout**: poller pings with `settings.icmp_timeout_seconds`
  (`icmp.py`'s `ping_host` already accepts `timeout`; the counter/threshold logic lives in the
  poller/state, not the pure ping fn).

## Ripple (required)
- `poller.tick(device, state, db, now, settings, *, ping=, snmp_poll=)`: uses
  `device.ip_address`, `device.primary_interface` (if_index + max_capacity), `device.snmp`;
  `port_identifier` = the interface's `port_identifier` (e.g. "eth0"); computes offline via
  debounce; passes congestion params to alerting.
- `app/main.py`: `DeviceStatus` maps `ip_address` → the API's existing `ip` field (iOS
  unchanged); poll interval from `settings.polling_interval_seconds`; `_poll_cycle(config,
  state, db)` passes `config.settings` to `tick`.
- Tests updated: `test_config.py`, `test_snmp.py`, `test_poller.py`, `test_alerting.py`,
  `test_api.py`; new tests for the failure counter + congestion rule.

## Files & secrets
- `app/devices.yaml` — the user's nested structure with `YOUR_ROUTER_EC2_PUBLIC_IP` /
  `YOUR_SWITCH_EC2_PUBLIC_IP` placeholders (user fills real IPs). **Git-ignored.**
- `app/devices.example.yaml` — committed template (placeholder IPs, demo creds).
- `.gitignore`: ignore `backend/app/devices.yaml` (keep example).
- `main.py` default config path stays `devices.yaml`; falls back to example if devices.yaml
  absent, so a fresh clone still boots.

## Out of scope
Multi-interface-per-device telemetry; SNMPv3 engine-id caching/optimization; credential
management beyond git-ignore.
