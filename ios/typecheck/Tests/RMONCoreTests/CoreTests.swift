import XCTest
@testable import RMONCore   // the symlinked AppModule sources compile as module "RMONCore"

final class CoreTests: XCTestCase {
    func testTelemetryDecodesSnakeCaseAndDate() throws {
        let json = """
        {"device_id":"SW-01","port_identifier":"Port 2 (ENI 2)","total_mbps":45.2,
         "rx_mbps":28.6,"tx_mbps":16.6,"rx_packets":"1.42M","tx_packets":"0.89M",
         "spike":"+312% spike detected","status":"ONLINE","timestamp":"2026-08-18T05:32:00Z"}
        """.data(using: .utf8)!
        let t = try Coders.decoder.decode(TelemetryData.self, from: json)
        XCTAssertEqual(t.deviceId, "SW-01")
        XCTAssertEqual(t.totalMbps, 45.2, accuracy: 0.001)
        XCTAssertEqual(t.rxPackets, "1.42M")
        XCTAssertTrue(t.isOnline)
        XCTAssertEqual(Int(t.timestamp.timeIntervalSince1970), 1_787_031_120)
    }

    func testAlertDecodesAndFlags() throws {
        let json = """
        {"alert_id":"ALT-9042","device_id":"SW-01","fault_title":"Port 2 Offline",
         "fault_description":"Link down","severity_level":"CRITICAL",
         "timestamp":"2026-08-18T05:32:10Z","acknowledgment_status":"Unacknowledged"}
        """.data(using: .utf8)!
        let a = try Coders.decoder.decode(FaultAlert.self, from: json)
        XCTAssertTrue(a.isCritical)
        XCTAssertFalse(a.isAcknowledged)
    }

    func testMockHasOfflineCriticalDevice() async throws {
        let m = MockDataSource()
        let devs = try await m.devices()
        XCTAssertTrue(devs.contains { $0.deviceId == "SW-03" && !$0.isOnline })
        let als = try await m.alerts(hours: 48)
        XCTAssertTrue(als.contains { $0.isCritical && !$0.isAcknowledged })
        let t = try await m.telemetry("SW-03")
        XCTAssertEqual(t.totalMbps, 0)
    }

    func testMockHistoryWindowLength() async throws {
        let h = try await MockDataSource().history("SW-01", window: 60)
        XCTAssertEqual(h.samples.count, 60)
    }
}
