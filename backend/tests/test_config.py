from app.config import load_config

YAML = """
devices:
  - device_id: "RT-01"
    name: "Virtual Core Router"
    ip_address: "10.0.0.1"
    device_type: "router"
    location: "AWS us-east-1"
    icon: "router"
    snmp:
      version: "3"
      username: "rmon_admin"
      auth_protocol: "SHA"
      auth_password: "fyp12345"
      priv_protocol: "AES"
      priv_password: "fyp12345"
      security_level: "authPriv"
      port: 161
    interfaces:
      - port_identifier: "eth0"
        if_index: 2
        max_capacity_mbps: 1000.0
settings:
  polling_interval_seconds: 1.0
  icmp_timeout_seconds: 2.0
  icmp_failure_threshold: 3
  congestion_threshold_percent: 85.0
"""

def test_load_config_snmpv3(tmp_path):
    p = tmp_path / "d.yaml"; p.write_text(YAML)
    cfg = load_config(p)
    assert cfg.settings.polling_interval_seconds == 1.0
    assert cfg.settings.icmp_failure_threshold == 3
    assert cfg.settings.congestion_threshold_percent == 85.0
    d = cfg.devices[0]
    assert d.device_id == "RT-01" and d.ip_address == "10.0.0.1" and d.device_type == "router"
    assert d.snmp.username == "rmon_admin" and d.snmp.auth_protocol == "SHA"
    assert d.snmp.priv_protocol == "AES" and d.snmp.security_level == "authPriv" and d.snmp.port == 161
    i = d.primary_interface
    assert i.port_identifier == "eth0" and i.if_index == 2 and i.max_capacity_mbps == 1000.0

def test_settings_defaults(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text('devices: []\n')  # no settings block -> defaults
    cfg = load_config(p)
    assert cfg.settings.polling_interval_seconds == 1.0 and cfg.settings.icmp_failure_threshold == 3
