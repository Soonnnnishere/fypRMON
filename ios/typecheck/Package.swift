// swift-tools-version:5.9
// TYPE-CHECK + CHECKS HARNESS ONLY — not shipped in the app.
//
// The real app is the Xcode project `ios/RMONDashboard`. This package's
// `RMONCore` target is a SYMLINK to that app's source folder
// (Sources/RMONCore -> ../../RMONDashboard/RMONDashboard), so
// `swift build` compiles the actual shipped app code against the macOS SDK.
// (Phase-1's `ios/RMONDashboard.swiftpm` is now frozen/reference-only.)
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
        // RMONCore symlinks to the Xcode app's source folder
        // (ios/RMONDashboard/RMONDashboard). Exclude the @main entry file
        // (a library target must not contain @main), the asset catalog, and
        // the entitlements plist (none are Swift source); compile all other
        // sources — including AppDelegate.swift, which is #if canImport(UIKit)
        // guarded and compiles to an empty file here.
        .target(name: "RMONCore", path: "Sources/RMONCore",
                exclude: ["RMONDashboardApp.swift", "Assets.xcassets", "RMONDashboard.entitlements"]),
        .executableTarget(name: "RMONChecks", dependencies: ["RMONCore"], path: "Checks"),
    ]
)
