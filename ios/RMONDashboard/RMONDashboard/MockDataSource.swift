import Foundation

struct MockDataSource: DataSource {
    private static let devs: [DeviceAsset] = [
        .init(deviceId: "SW-01", name: "Virtual Core Router", ip: "10.0.1.5",
              location: "AWS us-east-1", icon: "router", status: "ONLINE"),
        .init(deviceId: "SW-02", name: "Edge Switch 2", ip: "10.0.1.6",
              location: "AWS us-east-1", icon: "switch", status: "ONLINE"),
        .init(deviceId: "SW-03", name: "Edge Switch 3", ip: "10.0.1.7",
              location: "AWS us-west-2", icon: "switch", status: "OFFLINE"),
    ]

    func devices() async throws -> [DeviceAsset] { Self.devs }

    private func wave(_ id: String) -> Double {
        let t = Date().timeIntervalSince1970
        let base = id == "SW-01" ? 30.0 : 12.0
        return max(0, base + 15 * sin(t / 3) + Double.random(in: -2...2))
    }

    func telemetry(_ id: String) async throws -> TelemetryData {
        let online = id != "SW-03"
        let total = online ? wave(id) : 0
        let rx = (total * 0.62).rounded(toPlaces: 1)
        let tx = (total - rx).rounded(toPlaces: 1)
        return TelemetryData(
            deviceId: id, portIdentifier: "Port 2 (ENI 2)",
            totalMbps: total.rounded(toPlaces: 1), rxMbps: rx, txMbps: tx,
            rxPackets: "1.42M", txPackets: "0.89M",
            spike: total > 40 ? "+312% spike detected" : "Nominal",
            status: online ? "ONLINE" : "OFFLINE", timestamp: Date())
    }

    func history(_ id: String, window: Int) async throws -> TelemetryHistory {
        let online = id != "SW-03"
        let t = Date().timeIntervalSince1970
        let base = id == "SW-01" ? 30.0 : 12.0
        let samples = (0..<window).map { i -> Double in
            guard online else { return 0 }
            return max(0, base + 15 * sin((t - Double(window - i)) / 3)).rounded(toPlaces: 1)
        }
        return TelemetryHistory(deviceId: id, window: window, samples: samples)
    }

    func alerts(hours: Int) async throws -> [FaultAlert] {
        let now = Date()
        return [
            FaultAlert(alertId: "ALT-9042", deviceId: "SW-03",
                       faultTitle: "Port 2 (ENI 2) Offline",
                       faultDescription: "AWS EC2 Edge-Switch — Port 2 (ENI 2) Link Down. ICMP heartbeat timeout.",
                       severityLevel: "CRITICAL", timestamp: now,
                       acknowledgmentStatus: "Unacknowledged"),
            FaultAlert(alertId: "ALT-8817", deviceId: "SW-01",
                       faultTitle: "Traffic Spike",
                       faultDescription: "SW-01 throughput exceeds baseline.",
                       severityLevel: "WARNING", timestamp: now.addingTimeInterval(-3600),
                       acknowledgmentStatus: "System Auto-Resolved"),
        ]
    }

    func acknowledge(_ alertId: String) async throws -> FaultAlert {
        FaultAlert(alertId: alertId, deviceId: "SW-03",
                   faultTitle: "Port 2 (ENI 2) Offline",
                   faultDescription: "AWS EC2 Edge-Switch — Port 2 (ENI 2) Link Down.",
                   severityLevel: "CRITICAL", timestamp: Date(),
                   acknowledgmentStatus: "Acknowledged by SuperAdmin")
    }
}

extension Double {
    func rounded(toPlaces places: Int) -> Double {
        let p = pow(10.0, Double(places)); return (self * p).rounded() / p
    }
}
