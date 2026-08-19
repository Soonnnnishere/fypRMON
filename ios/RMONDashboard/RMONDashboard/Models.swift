import Foundation

struct DeviceAsset: Codable, Identifiable, Hashable {
    let deviceId: String
    let name: String
    let ip: String
    let location: String
    let icon: String
    let status: String
    var id: String { deviceId }
    var isOnline: Bool { status.uppercased() == "ONLINE" }
}

struct TelemetryData: Codable, Identifiable, Hashable {
    let deviceId: String
    let portIdentifier: String
    let totalMbps: Double
    let rxMbps: Double
    let txMbps: Double
    let rxPackets: String
    let txPackets: String
    let spike: String
    let status: String
    let timestamp: Date
    var id: String { deviceId }
    var isOnline: Bool { status.uppercased() == "ONLINE" }
}

struct TelemetryHistory: Codable {
    let deviceId: String
    let window: Int
    let samples: [Double]
}

struct FaultAlert: Codable, Identifiable, Hashable {
    let alertId: String
    let deviceId: String
    let faultTitle: String
    let faultDescription: String
    let severityLevel: String
    let timestamp: Date
    let acknowledgmentStatus: String
    var id: String { alertId }
    var isCritical: Bool { severityLevel.uppercased() == "CRITICAL" }
    var isAcknowledged: Bool { !acknowledgmentStatus.lowercased().contains("unack") }
}
