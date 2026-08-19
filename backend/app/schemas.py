from pydantic import BaseModel


class DeviceStatus(BaseModel):
    device_id: str
    name: str
    ip: str
    location: str
    icon: str
    status: str  # "ONLINE" | "OFFLINE"


class Telemetry(BaseModel):
    device_id: str
    port_identifier: str
    total_mbps: float
    rx_mbps: float
    tx_mbps: float
    rx_packets: str
    tx_packets: str
    spike: str
    status: str
    timestamp: str


class TelemetryHistory(BaseModel):
    device_id: str
    window: int
    samples: list[float]   # total_mbps samples, oldest -> newest


class Alert(BaseModel):
    alert_id: str
    device_id: str
    fault_title: str
    fault_description: str
    severity_level: str
    timestamp: str
    acknowledgment_status: str


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    role: str
    username: str


class DeviceTokenRequest(BaseModel):
    token: str
