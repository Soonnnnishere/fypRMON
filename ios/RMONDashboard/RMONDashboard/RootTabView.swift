import SwiftUI

struct RootTabView: View {
    @EnvironmentObject var app: AppModel
    @EnvironmentObject var auth: AuthStore

    var body: some View {
        Group {
            if auth.isAuthenticated {
                VStack(spacing: 0) {
                    authHeader
                    ZStack {
                        Palette.bg.ignoresSafeArea()
                        TabView {
                            AssetsView().tabItem { Label("Assets", systemImage: "server.rack") }
                            TelemetryView().tabItem { Label("Telemetry", systemImage: "waveform.path.ecg") }
                            AlertsView().tabItem { Label("Alerts", systemImage: "bell.badge") }
                        }
                        .tint(Palette.cyan)

                        if let crit = app.activeCritical {
                            CriticalAlertPanel(alert: crit)
                                .transition(.move(edge: .top).combined(with: .opacity))
                                .zIndex(1)
                        }
                    }
                    .animation(.spring(response: 0.4), value: app.activeCritical)
                }
            } else {
                LoginView()
            }
        }
        .preferredColorScheme(.dark)
    }

    private var authHeader: some View {
        HStack(spacing: 6) {
            Image(systemName: "person.crop.circle").foregroundStyle(Palette.textDim)
            Text(auth.username ?? "").font(.caption.bold()).foregroundStyle(.white)
            Text((auth.role ?? "?").uppercased())
                .font(.caption2.bold()).foregroundStyle(Palette.cyan)
            Spacer()
            // Mock has no real session to end and no way back to Mock from
            // LoginView (the Mock/Live picker lives in AssetsView, which is
            // gated behind isAuthenticated) — so Log Out is Live-only.
            if app.mode == .live {
                Button("Log Out") { auth.logout() }
                    .font(.caption2)
                    .buttonStyle(.bordered).tint(.gray)
            }
        }
        .padding(.horizontal)
        .padding(.vertical, 8)
        .background(Palette.bg)
    }
}
