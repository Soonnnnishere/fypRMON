// swift-tools-version:5.9
// Swift Playgrounds App project. Open this .swiftpm folder in Swift Playgrounds
// (File > Open) on macOS, then press Run. Targets iOS 16+.
import PackageDescription
import AppleProductTypes

let package = Package(
    name: "RMONDashboard",
    platforms: [
        .iOS("16.0")
    ],
    products: [
        .iOSApplication(
            name: "RMONDashboard",
            targets: ["AppModule"],
            displayVersion: "1.0",
            bundleVersion: "1",
            appIcon: .placeholder(icon: .network),
            accentColor: .presetColor(.cyan),
            supportedDeviceFamilies: [.pad, .phone],
            supportedInterfaceOrientations: [
                .portrait,
                .landscapeRight,
                .landscapeLeft,
                .portraitUpsideDown(.when(deviceFamilies: [.pad]))
            ]
        )
    ],
    targets: [
        .executableTarget(
            name: "AppModule",
            path: "Sources/AppModule"
        )
    ]
)
