import SwiftUI

struct AssetsView: View {
    @EnvironmentObject var app: AppModel
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                if let error = app.lastError {
                    errorBanner(error)
                }
                ForEach(app.devices) { d in
                    AssetCard(device: d, telemetry: app.telemetry[d.deviceId])
                }
                if app.devices.isEmpty {
                    Text(app.lastError ?? "Loading…").font(.footnote)
                        .foregroundStyle(Palette.textDim).padding(.top, 40)
                }
            }
            .padding()
        }
        .background(Palette.bg.ignoresSafeArea())
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text("Network Assets").font(.largeTitle.bold()).foregroundStyle(.white)
                Spacer()
                Picker("Source", selection: $app.mode) {
                    Text("Mock").tag(AppModel.Mode.mock)
                    Text("Live").tag(AppModel.Mode.live)
                }
                .pickerStyle(.segmented).frame(width: 140)
            }
            Text("\(app.onlineCount) Online • \(app.criticalCount) Critical")
                .font(.subheadline).foregroundStyle(Palette.textDim)
        }
    }

    private func errorBanner(_ error: String) -> some View {
        GlassCard {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundStyle(Palette.critical)
                Text(error).font(.footnote).foregroundStyle(Palette.critical)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
        }
    }
}

struct AssetCard: View {
    let device: DeviceAsset
    let telemetry: TelemetryData?
    private var online: Bool { telemetry?.isOnline ?? device.isOnline }
    private var iconName: String {
        switch device.icon {
        case "router": return "wifi.router"
        case "switch": return "square.split.bttm.left.filled"
        default:       return "network"
        }
    }
    var body: some View {
        GlassCard {
            HStack(spacing: 14) {
                Image(systemName: iconName)
                    .font(.title2).foregroundStyle(Palette.cyan)
                    .frame(width: 46, height: 46)
                    .background(Palette.cyan.opacity(0.12), in: RoundedRectangle(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 3) {
                    Text(device.name).font(.headline).foregroundStyle(.white)
                    Text("\(device.ip)  •  \(device.location)")
                        .font(.caption).foregroundStyle(Palette.textDim)
                }
                Spacer()
                StatusIndicator(online: online)
            }
        }
    }
}
