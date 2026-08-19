import SwiftUI

// Standard Swift Playgrounds app entry point. `@main` is unconditional so the
// Playgrounds build always has an entry point / Scene. The macOS type-check
// harness (ios/typecheck) EXCLUDES this file from its library target instead of
// relying on an #if guard here.
@main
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
