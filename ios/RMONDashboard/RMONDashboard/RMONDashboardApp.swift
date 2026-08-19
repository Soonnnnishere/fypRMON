import SwiftUI

// App entry point (Xcode iOS app target).
@main
struct RMONDashboardApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var app = AppModel()
    var body: some Scene {
        WindowGroup {
            RootTabView()
                .environmentObject(app)
                .environmentObject(app.auth)
                .task { app.start() }
        }
    }
}
