from dataclasses import dataclass
from pathlib import Path
import yaml


@dataclass
class Device:
    device_id: str
    name: str
    ip: str
    location: str
    icon: str
    snmp_community: str
    if_index: int


@dataclass
class Config:
    poll_interval_seconds: int
    devices: list[Device]


def load_config(path) -> Config:
    data = yaml.safe_load(Path(path).read_text())
    devices = [Device(**d) for d in data["devices"]]
    return Config(
        poll_interval_seconds=int(data.get("poll_interval_seconds", 2)),
        devices=devices,
    )
