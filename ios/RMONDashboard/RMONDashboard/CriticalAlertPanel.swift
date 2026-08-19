import SwiftUI

struct CriticalAlertPanel: View {
    @EnvironmentObject var app: AppModel
    let alert: FaultAlert
    var body: some View {
        VStack {
            GlassCard {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Image(systemName: "bell.badge.fill")
                        Text("NETWORK MONITOR").font(.caption.bold())
                        Spacer()
                        Text("now").font(.caption2)
                    }
                    .foregroundStyle(Palette.textDim)
                    HStack(spacing: 8) {
                        Circle().fill(Palette.critical).frame(width: 10, height: 10)
                            .shadow(color: Palette.critical, radius: 6)
                        Text("CRITICAL FAULT").font(.headline.bold()).foregroundStyle(.white)
                    }
                    Text(alert.faultDescription).font(.subheadline)
                        .foregroundStyle(.white.opacity(0.85)).fixedSize(horizontal: false, vertical: true)
                    HStack {
                        // RBAC-gated: viewers can dismiss/ignore but not acknowledge.
                        if app.canAcknowledge {
                            Button { Task { await app.acknowledge(alert) } } label: {
                                Text("Acknowledge").frame(maxWidth: .infinity)
                            }
                            .buttonStyle(.borderedProminent).tint(Palette.cyan)
                        }
                        Button { app.dismissCritical() } label: {
                            Text("Ignore").frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.bordered).tint(.gray)
                    }
                    .padding(.top, 4)
                }
            }
            .padding()
            Spacer()
        }
        .background(
            Color.black.opacity(0.4).ignoresSafeArea()
                .onTapGesture { app.dismissCritical() }
        )
    }
}
