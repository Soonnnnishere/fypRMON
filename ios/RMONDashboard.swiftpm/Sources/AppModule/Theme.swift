import SwiftUI

enum Palette {
    static let bg       = Color(red: 0.03, green: 0.04, blue: 0.06)
    static let cyan     = Color(red: 0.05, green: 0.85, blue: 1.00)
    static let critical = Color(red: 1.00, green: 0.24, blue: 0.30)
    static let warning  = Color(red: 1.00, green: 0.80, blue: 0.22)
    static let online   = Color(red: 0.20, green: 0.95, blue: 0.60)
    static let textDim  = Color.white.opacity(0.6)
}

struct GlassCard<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        content
            .padding(16)
            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 18))
            .overlay(RoundedRectangle(cornerRadius: 18)
                .strokeBorder(Color.white.opacity(0.08), lineWidth: 1))
    }
}

struct StatusIndicator: View {
    let online: Bool
    var body: some View {
        let c = online ? Palette.online : Palette.critical
        HStack(spacing: 6) {
            Circle().fill(c).frame(width: 9, height: 9).shadow(color: c, radius: 6)
            Text(online ? "ONLINE" : "OFFLINE").font(.caption2.bold()).foregroundStyle(c)
        }
    }
}

struct SeverityPill: View {
    let severity: String
    var body: some View {
        let crit = severity.uppercased() == "CRITICAL"
        let c = crit ? Palette.critical : Palette.warning
        Text(severity.uppercased())
            .font(.caption2.bold()).foregroundStyle(c)
            .padding(.horizontal, 10).padding(.vertical, 4)
            .background(c.opacity(0.15), in: Capsule())
            .overlay(Capsule().strokeBorder(c.opacity(0.5)))
    }
}
