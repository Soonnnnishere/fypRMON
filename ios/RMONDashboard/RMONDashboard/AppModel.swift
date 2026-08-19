import Foundation
import Combine

/// Posted by `AppDelegate` (iOS only) once APNs hands back a device token,
/// with the hex-encoded token in `userInfo["token"]`. Declared here (plain
/// Foundation, no UIKit) so it compiles under the macOS `ios/typecheck`
/// harness too, where `AppDelegate.swift` itself compiles out.
extension Notification.Name {
    static let apnsDeviceTokenReceived = Notification.Name("apnsDeviceTokenReceived")
}

@MainActor
final class AppModel: ObservableObject {
    enum Mode: String { case mock = "Mock", live = "Live" }

    let auth = AuthStore()

    @Published var mode: Mode = .mock { didSet { syncAuthForMode(); restart() } }
    @Published var devices: [DeviceAsset] = []
    @Published var telemetry: [String: TelemetryData] = [:]
    @Published var history: [String: [Double]] = [:]
    @Published var alerts: [FaultAlert] = []
    @Published var activeCritical: FaultAlert?
    @Published var lastError: String?

    private var pollTask: Task<Void, Never>?
    private var seenCritical: Set<String> = []

    /// Hex-encoded APNs device token, received via `.apnsDeviceTokenReceived`.
    /// Mock mode never registers a device token with the backend.
    private var pendingAPNsToken: String?
    private var apnsRegistered = false

    private var source: DataSource {
        mode == .mock ? MockDataSource() : LiveDataSource(baseURL: APIConfig.baseURL, token: auth.token)
    }

    /// Mock mode auto-authenticates a fake local admin (bypassing the login
    /// gate) so the demo runs fully offline with no backend. Live mode
    /// requires a real login: switching to Live drops any fake mock session
    /// so `RootTabView` shows `LoginView` until the user signs in.
    private func syncAuthForMode() {
        if mode == .mock {
            auth.authenticateMockAdmin()
        } else if auth.isMockSession {
            auth.logout()
        }
    }

    var canAcknowledge: Bool { auth.canAcknowledge }

    func start() {
        syncAuthForMode()
        restart()
        observeAPNsToken()
    }

    /// Listens for the device token `AppDelegate` posts once APNs registration
    /// completes. Actual registration with the backend happens lazily in
    /// `refreshOnce()` (via `registerAPNsTokenIfNeeded`) once both a token is
    /// known and the user is authenticated in Live mode — the token can
    /// arrive before or after login, in either order.
    private func observeAPNsToken() {
        NotificationCenter.default.addObserver(forName: .apnsDeviceTokenReceived, object: nil, queue: .main) { [weak self] note in
            guard let token = note.userInfo?["token"] as? String else { return }
            Task { @MainActor in
                self?.pendingAPNsToken = token
                self?.apnsRegistered = false
            }
        }
    }

    /// Registers the pending APNs device token with the backend once we have
    /// both a token and a Live-mode authenticated session. Mock mode is
    /// skipped entirely — there is no backend to register with. Re-checked
    /// every poll cycle (`refreshOnce`), so it self-heals across token
    /// arrival / login ordering and retries silently on transient failures.
    private func registerAPNsTokenIfNeeded() async {
        guard mode == .live else { return }
        guard auth.isAuthenticated else { apnsRegistered = false; return }
        guard !apnsRegistered, let tok = pendingAPNsToken, let live = source as? LiveDataSource else { return }
        do {
            try await live.registerAPNsToken(tok)
            apnsRegistered = true
        } catch {
            // Retry on the next poll cycle.
        }
    }

    private func restart() {
        pollTask?.cancel()
        seenCritical.removeAll()
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshOnce()
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
    }

    func refreshOnce() async {
        await registerAPNsTokenIfNeeded()
        let src = source
        do {
            let devs = try await src.devices()
            let als = try await src.alerts(hours: 48)
            var tel: [String: TelemetryData] = [:]
            var hist: [String: [Double]] = [:]
            for d in devs {
                tel[d.deviceId] = try? await src.telemetry(d.deviceId)
                hist[d.deviceId] = (try? await src.history(d.deviceId, window: 60))?.samples ?? []
            }
            self.devices = devs
            self.telemetry = tel
            self.history = hist
            self.alerts = als
            self.lastError = nil
            if let newCrit = als.first(where: { $0.isCritical && !$0.isAcknowledged && !seenCritical.contains($0.id) }) {
                seenCritical.insert(newCrit.id)
                self.activeCritical = newCrit
            }
        } catch {
            // Clear stale data so a Live-mode failure is visible instead of
            // silently showing the previous (e.g. Mock) snapshot.
            self.devices = []
            self.telemetry = [:]
            self.history = [:]
            self.alerts = []
            self.lastError = "\(error.localizedDescription) — is the backend running? Falling back to Mock recommended."
        }
    }

    func acknowledge(_ alert: FaultAlert) async {
        _ = try? await source.acknowledge(alert.id)
        if activeCritical?.id == alert.id { activeCritical = nil }
        await refreshOnce()
    }

    func dismissCritical() { activeCritical = nil }

    var onlineCount: Int { devices.filter { $0.isOnline }.count }
    var criticalCount: Int { alerts.filter { $0.isCritical && !$0.isAcknowledged }.count }
}
