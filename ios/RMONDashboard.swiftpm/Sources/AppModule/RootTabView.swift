import SwiftUI

struct RootTabView: View {
    @EnvironmentObject var app: AppModel
    var body: some View {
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
        .preferredColorScheme(.dark)
    }
}
