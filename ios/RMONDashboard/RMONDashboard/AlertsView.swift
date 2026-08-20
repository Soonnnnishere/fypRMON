import SwiftUI

struct AlertsView: View {
    @EnvironmentObject var app: AppModel
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Alert Log").font(.largeTitle.bold()).foregroundStyle(.white)
                    Text("Last 48 hours • \(app.alerts.count) events")
                        .font(.subheadline).foregroundStyle(Palette.textDim)
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                if app.alerts.isEmpty {
                    VStack(spacing: 12) {
                        Image(systemName: "checkmark.shield.fill")
                            .font(.system(size: 46)).foregroundStyle(Palette.online)
                        Text("No Active Alerts").font(.headline).foregroundStyle(.white)
                        Text("All monitored devices are healthy.")
                            .font(.subheadline).foregroundStyle(Palette.textDim)
                            .multilineTextAlignment(.center)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.top, 90)
                } else {
                    ForEach(app.alerts) { a in AlertCard(alert: a) }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding()
        }
        .background(Palette.bg.ignoresSafeArea())
    }
}

struct AlertCard: View {
    @EnvironmentObject var app: AppModel
    let alert: FaultAlert
    var body: some View {
        GlassCard {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Image(systemName: alert.isCritical ? "exclamationmark.triangle.fill" : "exclamationmark.circle")
                        .foregroundStyle(alert.isCritical ? Palette.critical : Palette.warning)
                    Text(alert.faultTitle).font(.headline).foregroundStyle(.white)
                    Spacer()
                    SeverityPill(severity: alert.severityLevel)
                }
                Text(alert.faultDescription).font(.footnote).foregroundStyle(Palette.textDim)
                HStack(spacing: 6) {
                    Image(systemName: alert.isAcknowledged ? "checkmark.seal.fill" : "clock")
                        .font(.caption2)
                        .foregroundStyle(alert.isAcknowledged ? Palette.online : Palette.textDim)
                    Text(alert.acknowledgmentStatus).font(.caption2).foregroundStyle(Palette.textDim)
                    Spacer()
                    Text(alert.timestamp, style: .time).font(.caption2).foregroundStyle(Palette.textDim)
                }
                // Acknowledge is RBAC-gated: only shown to admins, and only
                // while the alert is still unacknowledged. Viewers never see it.
                if !alert.isAcknowledged && app.canAcknowledge {
                    Button {
                        Task { await app.acknowledge(alert) }
                    } label: {
                        Text("Acknowledge").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent).tint(Palette.cyan)
                    .padding(.top, 2)
                }
            }
        }
    }
}
