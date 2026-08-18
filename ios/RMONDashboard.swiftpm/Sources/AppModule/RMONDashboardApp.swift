import SwiftUI

#if os(iOS)
@main
#endif
struct RMONDashboardApp: App {
    @StateObject private var app = AppModel()
    var body: some Scene {
        WindowGroup {
            RootTabView()
                .environmentObject(app)
                .task { app.start() }
        }
    }
}
