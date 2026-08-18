// swift-tools-version:5.9
// TYPE-CHECK + TEST HARNESS ONLY — not shipped in the app.
//
// The real app is `ios/RMONDashboard.swiftpm`, opened in Swift Playgrounds.
// This package's `RMONCore` target is a SYMLINK to that app's source folder
// (Sources/RMONCore -> ../../RMONDashboard.swiftpm/Sources/AppModule), so
// `swift build` compiles the actual app code against the macOS SDK and
// `swift test` runs XCTest against the Codable models / mock data source —
// giving real verification without Xcode or an iOS SDK.
//
// iOS-only APIs in the app MUST be guarded with `#if os(iOS)` /
// `#if canImport(UIKit)` so they compile out here but remain active in Playgrounds.
import PackageDescription

let package = Package(
    name: "RMONCore",
    platforms: [.macOS(.v13)],
    targets: [
        .target(name: "RMONCore", path: "Sources/RMONCore"),
        .testTarget(name: "RMONCoreTests", dependencies: ["RMONCore"],
                    path: "Tests/RMONCoreTests"),
    ]
)
