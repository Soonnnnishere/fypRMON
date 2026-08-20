import Foundation

enum APIConfig {
    // Live mode points at the RMON Edge Server on EC2 over HTTPS. The backend
    // serves a self-signed cert, so requests go through `session` below, whose
    // delegate trusts that cert for `backendHost` (Mock mode stays offline).
    static let backendHost = "54.252.207.179"
    static let baseURL = URL(string: "https://\(backendHost):8443")!

    /// URLSession that accepts the edge server's self-signed certificate for
    /// `backendHost` only; every other host uses normal system trust.
    static let session = URLSession(configuration: .default,
                                    delegate: SelfSignedTrust(),
                                    delegateQueue: nil)
}

/// Trusts the RMON edge server's self-signed TLS cert for `APIConfig.backendHost`.
/// Any other host falls back to default trust evaluation, so this is scoped and safe.
final class SelfSignedTrust: NSObject, URLSessionDelegate {
    func urlSession(_ session: URLSession,
                    didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              challenge.protectionSpace.host == APIConfig.backendHost,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }
}

enum Coders {
    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .iso8601
        return d
    }()
    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()
}

/// Response body of `POST /auth/login`.
struct TokenResponse: Codable {
    let accessToken: String
    let tokenType: String
    let role: String
    let username: String
}

enum APIError: Error, LocalizedError {
    case http(Int)
    var errorDescription: String? {
        switch self {
        case .http(let code): return "Server returned HTTP \(code)"
        }
    }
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
    let token: String?

    init(baseURL: URL, token: String? = nil) {
        self.baseURL = baseURL
        self.token = token
    }

    private func url(_ path: String, query: [String: String] = [:]) -> URL {
        var comps = URLComponents(url: baseURL.appendingPathComponent(path),
                                  resolvingAgainstBaseURL: false)!
        if !query.isEmpty {
            comps.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
        }
        return comps.url!
    }

    private func authorized(_ req: URLRequest) -> URLRequest {
        var req = req
        if let token { req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        return req
    }

    private func send<T: Decodable>(_ req: URLRequest) async throws -> T {
        let (data, response) = try await APIConfig.session.data(for: authorized(req))
        if let http = response as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            throw APIError.http(http.statusCode)
        }
        return try Coders.decoder.decode(T.self, from: data)
    }

    private func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        try await send(URLRequest(url: url(path, query: query)))
    }

    private func post<T: Decodable>(_ path: String, body: Encodable? = nil) async throws -> T {
        var req = URLRequest(url: url(path))
        req.httpMethod = "POST"
        if let body {
            req.httpBody = try Coders.encoder.encode(AnyEncodable(body))
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        return try await send(req)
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
        try await post("/alerts/\(alertId)/ack")
    }

    private struct LoginBody: Encodable { let username: String; let password: String }
    func login(username: String, password: String) async throws -> TokenResponse {
        try await post("/auth/login", body: LoginBody(username: username, password: password))
    }

    private struct DeviceTokenBody: Encodable { let token: String }
    private struct RegisterResponse: Decodable { let status: String }
    func registerAPNsToken(_ apnsToken: String) async throws {
        let _: RegisterResponse = try await post("/apns/register", body: DeviceTokenBody(token: apnsToken))
    }
}

/// Type-erasing box so `post(_:body:)` can accept any `Encodable` payload
/// without making `LiveDataSource`'s methods generic over the body type.
private struct AnyEncodable: Encodable {
    private let encodeClosure: (Encoder) throws -> Void
    init(_ wrapped: Encodable) { encodeClosure = wrapped.encode }
    func encode(to encoder: Encoder) throws { try encodeClosure(encoder) }
}
