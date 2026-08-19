import SwiftUI

/// Shown in Live mode until a real session exists. Mock mode never reaches
/// this view — `AppModel` auto-authenticates a fake admin so the demo runs
/// offline (see `AuthStore.authenticateMockAdmin`).
struct LoginView: View {
    @EnvironmentObject var auth: AuthStore
    @EnvironmentObject var app: AppModel
    @State private var username = ""
    @State private var password = ""
    @State private var errorMessage: String?
    @State private var isLoading = false

    var body: some View {
        ZStack {
            Palette.bg.ignoresSafeArea()
            VStack(spacing: 22) {
                VStack(spacing: 6) {
                    Image(systemName: "shield.lefthalf.filled")
                        .font(.system(size: 42)).foregroundStyle(Palette.cyan)
                    Text("RMON Dashboard").font(.title2.bold()).foregroundStyle(.white)
                    Text("Sign in to continue").font(.footnote).foregroundStyle(Palette.textDim)
                }
                GlassCard {
                    VStack(spacing: 14) {
                        TextField("Username", text: $username)
                            .textFieldStyle(.roundedBorder)
                        SecureField("Password", text: $password)
                            .textFieldStyle(.roundedBorder)
                        if let errorMessage {
                            Text(errorMessage).font(.caption).foregroundStyle(Palette.critical)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Button {
                            Task { await submit() }
                        } label: {
                            if isLoading {
                                ProgressView().frame(maxWidth: .infinity)
                            } else {
                                Text("Log In").frame(maxWidth: .infinity)
                            }
                        }
                        .buttonStyle(.borderedProminent).tint(Palette.cyan)
                        .disabled(username.isEmpty || password.isEmpty || isLoading)
                    }
                }
                .frame(maxWidth: 340)
            }
            .padding()
        }
        .overlay(alignment: .topLeading) {
            // Escape hatch: return to the offline Mock demo instead of being
            // stranded here when Live has no session (the Mock/Live toggle
            // lives in the Assets tab, unreachable while this view is shown).
            Button {
                app.mode = .mock
            } label: {
                Label("Back to Mock", systemImage: "chevron.left")
                    .font(.body.weight(.medium))
                    .foregroundStyle(Palette.cyan)
                    .padding()
            }
        }
    }

    private func submit() async {
        errorMessage = nil
        isLoading = true
        defer { isLoading = false }
        do {
            try await auth.login(username: username, password: password)
        } catch {
            errorMessage = "Login failed — check credentials and that the backend is reachable."
        }
    }
}
