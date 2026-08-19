import Foundation
import Combine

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
