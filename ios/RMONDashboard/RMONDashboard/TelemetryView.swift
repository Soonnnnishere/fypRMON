import SwiftUI
import Charts

struct TelemetryView: View {
    @EnvironmentObject var app: AppModel
    @State private var selected: String?

    private var deviceId: String { selected ?? app.devices.first?.deviceId ?? "SW-01" }
    private var tel: TelemetryData? { app.telemetry[deviceId] }
    private var samples: [Double] { app.history[deviceId] ?? [] }
    private var device: DeviceAsset? { app.devices.first { $0.deviceId == deviceId } }

    private func iconName(_ icon: String) -> String {
        switch icon {
        case "router": return "wifi.router"
        case "switch": return "square.split.bttm.left.filled"
        default:       return "network"
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                picker
                deviceHeader
                readout
                chart
                rxtx
                ExportButton(deviceId: deviceId, tel: tel)
            }
            .padding()
        }
        .background(Palette.bg.ignoresSafeArea())
    }

    private var picker: some View {
        Picker("Device", selection: Binding(get: { deviceId }, set: { selected = $0 })) {
            ForEach(app.devices) { d in
                Label(d.deviceId, systemImage: iconName(d.icon)).tag(d.deviceId)
            }
        }
        .pickerStyle(.segmented)
    }

    // Identifies the selected device unambiguously: type icon + full name + ID·IP + status.
    private var deviceHeader: some View {
        GlassCard {
            HStack(spacing: 14) {
                Image(systemName: iconName(device?.icon ?? "network"))
                    .font(.system(size: 30))
                    .foregroundStyle(Palette.cyan)
                    .frame(width: 44)
                VStack(alignment: .leading, spacing: 3) {
                    Text(device?.name ?? deviceId)
                        .font(.headline).foregroundStyle(.white)
                    Text("\(deviceId) · \(device?.ip ?? "—")")
                        .font(.caption).foregroundStyle(Palette.textDim)
                }
                Spacer()
                statusPill
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var statusPill: some View {
        let onl = tel?.isOnline ?? device?.isOnline ?? false
        return Text(onl ? "ONLINE" : "OFFLINE")
            .font(.caption2.bold())
            .foregroundStyle(onl ? Palette.online : Palette.critical)
            .padding(.horizontal, 10).padding(.vertical, 5)
            .background((onl ? Palette.online : Palette.critical).opacity(0.15), in: Capsule())
    }

    private var readout: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("LIVE THROUGHPUT").font(.caption.bold()).foregroundStyle(Palette.textDim)
            Text(String(format: "%.1f Mbps", tel?.totalMbps ?? 0))
                .font(.system(size: 46, weight: .bold, design: .rounded))
                .foregroundStyle(Palette.cyan)
                .shadow(color: Palette.cyan.opacity(0.6), radius: 12)
            Text(tel?.spike ?? "Nominal").font(.subheadline)
                .foregroundStyle((tel?.spike ?? "").contains("spike") ? Palette.warning : Palette.textDim)
        }
    }

    private var chart: some View {
        GlassCard {
            Chart(Array(samples.enumerated()), id: \.offset) { idx, v in
                LineMark(x: .value("t", idx), y: .value("Mbps", v))
                    .foregroundStyle(Palette.cyan)
                    .interpolationMethod(.catmullRom)
                AreaMark(x: .value("t", idx), y: .value("Mbps", v))
                    .foregroundStyle(.linearGradient(colors: [Palette.cyan.opacity(0.45), .clear],
                                                     startPoint: .top, endPoint: .bottom))
                    .interpolationMethod(.catmullRom)
            }
            .chartXAxis {
                AxisMarks(values: xTicks) { value in
                    AxisValueLabel {
                        if let i = value.as(Int.self) { Text(xLabel(i)).font(.caption2) }
                    }
                }
            }
            .chartYAxis { AxisMarks { AxisValueLabel().font(.caption2) } }
            .frame(height: 200)
        }
    }

    private var xTicks: [Int] {
        guard samples.count > 1 else { return [0] }
        return [0, samples.count / 2, samples.count - 1]
    }
    private func xLabel(_ i: Int) -> String {
        guard !samples.isEmpty else { return "" }
        let secondsAgo = max(0, samples.count - 1 - i)
        return secondsAgo == 0 ? "now" : "-\(secondsAgo)s"
    }

    private var rxtx: some View {
        HStack(spacing: 14) {
            metric(title: "RX — INBOUND", mbps: tel?.rxMbps ?? 0, packets: tel?.rxPackets ?? "0")
            metric(title: "TX — OUTBOUND", mbps: tel?.txMbps ?? 0, packets: tel?.txPackets ?? "0")
        }
    }
    private func metric(title: String, mbps: Double, packets: String) -> some View {
        GlassCard {
            VStack(alignment: .leading, spacing: 6) {
                Text(title).font(.caption2.bold()).foregroundStyle(Palette.textDim)
                Text(String(format: "%.1f Mbps", mbps)).font(.title3.bold()).foregroundStyle(.white)
                Text("\(packets) packets").font(.caption).foregroundStyle(Palette.textDim)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
