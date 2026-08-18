from app.config import load_config


def test_load_config(tmp_path):
    (tmp_path / "d.yaml").write_text(
        "poll_interval_seconds: 5\ndevices:\n  - device_id: SW-01\n"
        "    name: R1\n    ip: 127.0.0.1\n    location: L\n    icon: router\n"
        "    snmp_community: public\n    if_index: 1\n")
    cfg = load_config(tmp_path / "d.yaml")
    assert cfg.poll_interval_seconds == 5
    assert cfg.devices[0].device_id == "SW-01"
    assert cfg.devices[0].if_index == 1
