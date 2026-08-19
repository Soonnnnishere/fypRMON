import Foundation
@testable import RMONCore

// Runtime verification without XCTest (Command Line Tools has no XCTest).
// `swift run RMONChecks` — exits non-zero if any check fails.
@main
struct Checks {
    static var failures = 0

    static func check(_ cond: Bool, _ msg: String) {
        if cond { print("ok  - \(msg)") } else { print("FAIL - \(msg)"); failures += 1 }
    }

    static func main() async {
        // --- TelemetryData decodes snake_case + ISO-8601 date ---
        let telJSON = """
        {"device_id":"SW-01","port_identifier":"Port 2 (ENI 2)","total_mbps":45.2,
         "rx_mbps":28.6,"tx_mbps":16.6,"rx_packets":"1.42M","tx_packets":"0.89M",
         "spike":"+312% spike detected","status":"ONLINE","timestamp":"2026-08-18T05:32:00Z"}
        """.data(using: .utf8)!
        do {
            let t = try Coders.decoder.decode(TelemetryData.self, from: telJSON)
            check(t.deviceId == "SW-01", "telemetry.deviceId maps device_id")
            check(abs(t.totalMbps - 45.2) < 0.001, "telemetry.totalMbps maps total_mbps")
            check(t.rxPackets == "1.42M", "telemetry.rxPackets maps rx_packets")
            check(t.isOnline, "telemetry.isOnline true for ONLINE")
            check(Int(t.timestamp.timeIntervalSince1970) == 1_787_031_120,
                  "telemetry.timestamp parsed as ISO-8601 (epoch 1787031120)")
        } catch { check(false, "telemetry decode threw: \(error)") }

        // --- FaultAlert decodes + flags ---
        let alJSON = """
        {"alert_id":"ALT-9042","device_id":"SW-01","fault_title":"Port 2 Offline",
         "fault_description":"Link down","severity_level":"CRITICAL",
         "timestamp":"2026-08-18T05:32:10Z","acknowledgment_status":"Unacknowledged"}
        """.data(using: .utf8)!
        do {
            let a = try Coders.decoder.decode(FaultAlert.self, from: alJSON)
            check(a.isCritical, "alert.isCritical true for CRITICAL")
            check(!a.isAcknowledged, "alert.isAcknowledged false for Unacknowledged")
        } catch { check(false, "alert decode threw: \(error)") }

        // --- MockDataSource shape ---
        let m = MockDataSource()
        do {
            let devs = try await m.devices()
            check(devs.contains { $0.deviceId == "SW-03" && !$0.isOnline },
                  "mock has offline device SW-03")
            let als = try await m.alerts(hours: 48)
            check(als.contains { $0.isCritical && !$0.isAcknowledged },
                  "mock has an unacknowledged critical alert")
            let t3 = try await m.telemetry("SW-03")
            check(t3.totalMbps == 0, "mock offline device reports 0 Mbps")
            let h = try await m.history("SW-01", window: 60)
            check(h.samples.count == 60, "mock history returns `window` samples")
        } catch { check(false, "mock threw: \(error)") }

        // --- TokenResponse decodes snake_case (POST /auth/login response) ---
        let tokJSON = """
        {"access_token":"abc.def.ghi","token_type":"bearer","role":"admin","username":"soon"}
        """.data(using: .utf8)!
        do {
            let tok = try Coders.decoder.decode(TokenResponse.self, from: tokJSON)
            check(tok.accessToken == "abc.def.ghi", "token.accessToken maps access_token")
            check(tok.tokenType == "bearer", "token.tokenType maps token_type")
            check(tok.role == "admin", "token.role decodes")
            check(tok.username == "soon", "token.username decodes")
        } catch { check(false, "TokenResponse decode threw: \(error)") }

        if failures > 0 { print("\n\(failures) CHECK(S) FAILED"); exit(1) }
        print("\nALL CHECKS PASSED")
    }
}
