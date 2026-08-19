import SwiftUI

// App entry point (Xcode iOS app target).
@main
struct RMONDashboardApp: App {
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
