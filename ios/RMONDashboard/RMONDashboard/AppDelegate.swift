// Registers for remote (push) notifications and hands the resulting APNs
// device token to `AppModel` (via `NotificationCenter`) so `AppModel` — which
// owns `mode`/`auth` — can decide whether/when to POST it to the backend
// (Live mode only, once authenticated; see `AppModel.registerAPNsTokenIfNeeded`).
//
// Entirely guarded behind `canImport(UIKit)` so this file compiles to nothing
// under the macOS `ios/typecheck` harness (no UIKit/UserNotifications there)
// while staying fully active in the real iOS app (Xcode target).
#if canImport(UIKit)
import UIKit
import UserNotifications

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                      didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { granted, _ in
            guard granted else { return }
            DispatchQueue.main.async {
                UIApplication.shared.registerForRemoteNotifications()
            }
        }
        return true
    }

    func application(_ application: UIApplication,
                      didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hexToken = deviceToken.map { String(format: "%02.2hhx", $0) }.joined()
        NotificationCenter.default.post(name: .apnsDeviceTokenReceived, object: nil,
                                         userInfo: ["token": hexToken])
    }

    func application(_ application: UIApplication,
                      didFailToRegisterForRemoteNotificationsWithError error: Error) {
        print("APNs registration failed: \(error.localizedDescription)")
    }

    // Show foreground pushes instead of silently swallowing them.
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                 willPresent notification: UNNotification,
                                 withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}
#endif
