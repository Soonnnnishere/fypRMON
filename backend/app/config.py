from dataclasses import dataclass
from pathlib import Path
import yaml


@dataclass
class SNMPConfig:
    version: str
    username: str
    auth_protocol: str
    auth_password: str
    priv_protocol: str
    priv_password: str
    security_level: str
    port: int = 161


@dataclass
class Interface:
    port_identifier: str
    if_index: int
    max_capacity_mbps: float


@dataclass
class Device:
    device_id: str
    name: str
    ip_address: str
    device_type: str
    location: str
    icon: str
    snmp: SNMPConfig
    interfaces: list

    @property
    def primary_interface(self) -> Interface:
        return self.interfaces[0]


@dataclass
class Settings:
    polling_interval_seconds: float = 1.0
    icmp_timeout_seconds: float = 2.0
    icmp_failure_threshold: int = 3
    congestion_threshold_percent: float = 85.0


@dataclass
class Config:
    settings: Settings
    devices: list


def load_config(path) -> Config:
    data = yaml.safe_load(Path(path).read_text()) or {}
    devices = []
    for d in (data.get("devices") or []):
        snmp = SNMPConfig(**d["snmp"])
        interfaces = [Interface(**i) for i in d["interfaces"]]
        devices.append(Device(
            device_id=d["device_id"], name=d["name"], ip_address=d["ip_address"],
            device_type=d["device_type"], location=d["location"], icon=d["icon"],
            snmp=snmp, interfaces=interfaces))
    settings = Settings(**(data.get("settings") or {}))
    return Config(settings=settings, devices=devices)
