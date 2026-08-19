import Foundation
import Combine
import Security

/// Minimal Keychain wrapper for persisting the auth token/role/username
/// across launches. Built directly on the `Security` framework
/// (SecItemAdd / SecItemCopyMatching / SecItemDelete) — no third-party
/// dependency, no UIKit. `Security` is available on macOS as well as iOS,
/// so this compiles and runs cleanly under the `ios/typecheck` harness too.
enum KeychainHelper {
    private static let service = "com.rmon.dashboard.auth"

    private static func query(_ key: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
        ]
    }

    static func save(_ value: String, forKey key: String) {
        SecItemDelete(query(key) as CFDictionary)
        var attrs = query(key)
        attrs[kSecValueData as String] = Data(value.utf8)
        SecItemAdd(attrs as CFDictionary, nil)
    }

    static func read(forKey key: String) -> String? {
        var q = query(key)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        let status = SecItemCopyMatching(q as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    static func delete(forKey key: String) {
        SecItemDelete(query(key) as CFDictionary)
    }
}

/// Holds the current auth session (token/role/username) and persists it to
/// the Keychain. Two ways a session comes to exist:
///  - Mock mode auto-authenticates a fake local "admin" (`authenticateMockAdmin`)
///    so the demo runs fully offline with no backend and no login screen.
///  - Live mode requires a real `login(username:password:)` against
///    `POST /auth/login`, and the resulting token/role/username are persisted
///    to the Keychain so the session survives relaunch.
@MainActor
final class AuthStore: ObservableObject {
    private enum Key {
        static let token = "token"
        static let role = "role"
        static let username = "username"
    }

    @Published private(set) var token: String?
    @Published private(set) var role: String?
    @Published private(set) var username: String?

    /// True when the current session is the Mock-mode fake admin rather than
    /// a real, Keychain-persisted login — lets Live mode force a fresh login
    /// instead of silently reusing the fake session.
    private(set) var isMockSession = false

    var isAuthenticated: Bool { token != nil }
    var canAcknowledge: Bool { role == "admin" }

    init() {
        token = KeychainHelper.read(forKey: Key.token)
        role = KeychainHelper.read(forKey: Key.role)
        username = KeychainHelper.read(forKey: Key.username)
    }

    func authenticateMockAdmin() {
        guard !isAuthenticated || isMockSession else { return }
        token = "mock-token"
        role = "admin"
        username = "demo-admin"
        isMockSession = true
    }

    func login(username: String, password: String) async throws {
        let client = LiveDataSource(baseURL: APIConfig.baseURL)
        let resp = try await client.login(username: username, password: password)
        token = resp.accessToken
        role = resp.role
        self.username = resp.username
        isMockSession = false
        KeychainHelper.save(resp.accessToken, forKey: Key.token)
        KeychainHelper.save(resp.role, forKey: Key.role)
        KeychainHelper.save(resp.username, forKey: Key.username)
    }

    func logout() {
        token = nil
        role = nil
        username = nil
        isMockSession = false
        KeychainHelper.delete(forKey: Key.token)
        KeychainHelper.delete(forKey: Key.role)
        KeychainHelper.delete(forKey: Key.username)
    }
}
