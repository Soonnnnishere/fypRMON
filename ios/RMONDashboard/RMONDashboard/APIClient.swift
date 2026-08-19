import Foundation

enum APIConfig {
    // Running Swift Playgrounds on the same Mac as the backend.
    // Live mode needs this backend reachable; plain-HTTP localhost may be
    // blocked by App Transport Security in Swift Playgrounds, so Mock is the
    // safe default.
    static let baseURL = URL(string: "http://localhost:8000")!
}

enum Coders {
    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .iso8601
        return d
    }()
}

protocol DataSource: Sendable {
    func devices() async throws -> [DeviceAsset]
    func telemetry(_ deviceId: String) async throws -> TelemetryData
    func history(_ deviceId: String, window: Int) async throws -> TelemetryHistory
    func alerts(hours: Int) async throws -> [FaultAlert]
    func acknowledge(_ alertId: String) async throws -> FaultAlert
}

struct LiveDataSource: DataSource {
    let baseURL: URL

    private func url(_ path: String, query: [String: String] = [:]) -> URL {
        var comps = URLComponents(url: baseURL.appendingPathComponent(path),
                                  resolvingAgainstBaseURL: false)!
        if !query.isEmpty {
            comps.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
        }
        return comps.url!
    }

    private func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        let (data, _) = try await URLSession.shared.data(from: url(path, query: query))
        return try Coders.decoder.decode(T.self, from: data)
    }

    func devices() async throws -> [DeviceAsset] { try await get("/devices") }
    func telemetry(_ id: String) async throws -> TelemetryData { try await get("/telemetry/\(id)") }
    func history(_ id: String, window: Int) async throws -> TelemetryHistory {
        try await get("/telemetry/\(id)/history", query: ["window": String(window)])
    }
    func alerts(hours: Int) async throws -> [FaultAlert] {
        try await get("/alerts", query: ["hours": String(hours)])
    }
    func acknowledge(_ alertId: String) async throws -> FaultAlert {
        var req = URLRequest(url: url("/alerts/\(alertId)/ack"))
        req.httpMethod = "POST"
        let (data, _) = try await URLSession.shared.data(for: req)
        return try Coders.decoder.decode(FaultAlert.self, from: data)
    }
}
