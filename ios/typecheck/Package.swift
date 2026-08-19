// swift-tools-version:5.9
// TYPE-CHECK + CHECKS HARNESS ONLY — not shipped in the app.
//
// The real app is `ios/RMONDashboard.swiftpm`, opened in Swift Playgrounds.
// This package's `RMONCore` target is a SYMLINK to that app's source folder
// (Sources/RMONCore -> ../../RMONDashboard.swiftpm/Sources/AppModule), so
// `swift build` compiles the actual app code against the macOS SDK.
//
// XCTest is NOT available in Command Line Tools (no Xcode), so instead of a
// test target we ship an executable `RMONChecks` that runs runtime assertions
// on the Codable models / mock data source. Run it with:
//     swift run RMONChecks
//
// iOS-only APIs in the app MUST be guarded with `#if os(iOS)` /
// `#if canImport(UIKit)` so they compile out here but stay active in Playgrounds.
import PackageDescription

let package = Package(
    name: "RMONCore",
    platforms: [.macOS(.v13)],
    targets: [
        // RMONCore symlinks to the .swiftpm ROOT (flat Playgrounds layout).
        // Exclude the app's Package.swift (imports PackageDescription/
        // AppleProductTypes, unavailable on macOS) and the @main entry file
        // (a library target must not contain @main); compile all other sources.
        .target(name: "RMONCore", path: "Sources/RMONCore",
                exclude: ["Package.swift", "RMONDashboardApp.swift"]),
        .executableTarget(name: "RMONChecks", dependencies: ["RMONCore"], path: "Checks"),
    ]
)
