import SwiftUI

struct AccountCard: View {
    @Environment(AppStore.self) private var store
    @State private var confirmSignOut = false
    @State private var confirmDelete = false
    @State private var typeDelete = false
    @State private var deleteText = ""
    @State private var deleting = false
    @State private var confirmLoadCleared = false
    @State private var exportedLocalCopy: URL?

    var body: some View {
        @Bindable var store = store
        VStack(alignment: .leading, spacing: 12) {
            Text("Account & sync").font(AteFont.display(18))
                .accessibilityIdentifier("accountSyncTitle")
            if !store.accountAvailable {
                Text("Cloud sync isn't configured in this build.").font(AteFont.body(14)).foregroundStyle(Theme.mutedForeground)
            } else if let s = store.session {
                Label(s.email.isEmpty ? "Signed in" : s.email, systemImage: "person.crop.circle.fill")
                    .font(AteFont.body(15, .semibold)).accessibilityIdentifier("accountEmail")
                HStack(spacing: 6) {
                    if store.syncState == .syncing { ProgressView().controlSize(.small) }
                    Text(store.syncState.label).font(AteFont.body(13)).foregroundStyle(Theme.mutedForeground)
                        .accessibilityIdentifier("syncStatus")
                }
                if store.accountClearedElsewhere {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Your account was cleared on another device. This iPhone still holds a copy that can no longer sync, and nothing from it has been uploaded.")
                            .font(AteFont.body(13)).foregroundStyle(Theme.destructive)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("clearedElsewhereNotice")
                        HStack(spacing: 8) {
                            Button { exportedLocalCopy = store.exportLocalCopy() } label: {
                                Label("Export a copy", systemImage: "square.and.arrow.up")
                                    .lineLimit(1).minimumScaleFactor(0.8)
                                    .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(.ate(.secondary, height: 44, full: true))
                            .accessibilityIdentifier("exportLocalCopyButton")
                            Button { confirmLoadCleared = true } label: {
                                Text("Load cleared account").lineLimit(1)
                                    .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(.ate(.destructiveGhost, height: 44, full: true))
                            .accessibilityIdentifier("loadClearedAccountButton")
                        }
                        if let exportedLocalCopy {
                            ShareLink(item: exportedLocalCopy) {
                                Label("Share the exported copy", systemImage: "doc")
                            }.font(AteFont.body(13))
                        }
                    }
                    .confirmationDialog("Replace this iPhone's copy?", isPresented: $confirmLoadCleared, titleVisibility: .visible) {
                        Button("Erase this iPhone's copy and load the cleared account", role: .destructive) {
                            store.loadClearedAccount()
                        }
                        Button("Cancel", role: .cancel) {}
                    } message: {
                        Text("The copy on this iPhone will be erased and replaced by the cleared account. Anything you exported is kept. This cannot be undone.")
                    }
                }
                // Equal-width, full-height 44pt rows (was a wrap layout that squeezed Sync into a tall narrow box).
                HStack(spacing: 8) {
                    Button { Task { await store.syncNow() } } label: {
                        Label("Sync now", systemImage: "arrow.triangle.2.circlepath").lineLimit(1).minimumScaleFactor(0.8)
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.ate(.secondary, height: 44, full: true)).disabled(store.syncState == .syncing)
                    .accessibilityIdentifier("syncNowButton")
                    Button { confirmSignOut = true } label: {
                        Text("Sign out").lineLimit(1).frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.ate(.outline, height: 44, full: true))
                    .accessibilityIdentifier("signOutButton")
                    .confirmationDialog("Sign out of ate?", isPresented: $confirmSignOut, titleVisibility: .visible) {
                        Button("Sign out, keep recipes on this iPhone") { Task { await store.signOut(removeLocalData: false) } }
                        Button("Sign out and remove local data", role: .destructive) { Task { await store.signOut(removeLocalData: true) } }
                        Button("Cancel", role: .cancel) {}
                    } message: { Text("Your synced recipes stay in your account either way.") }
                }
                .fixedSize(horizontal: false, vertical: true)
                Divider().padding(.vertical, 4)
                Text("Danger zone").font(AteFont.body(14, .semibold)).foregroundStyle(Theme.destructive)
                Text("Deleting your account permanently removes it, your synced recipes, and shares created by this account from ate's server and this iPhone.")
                    .font(AteFont.body(13)).foregroundStyle(Theme.mutedForeground)
                Button { confirmDelete = true } label: {
                    HStack { if deleting { ProgressView() }; Label("Delete account", systemImage: "trash") }
                }.buttonStyle(.ate(.destructiveGhost, height: 40)).disabled(deleting).accessibilityIdentifier("deleteAccountButton")
            } else {
                Text("Sign in to sync your recipes and shopping list across devices. Everything keeps working offline without an account.")
                    .font(AteFont.body(14)).foregroundStyle(Theme.mutedForeground)
                if case .failed(let message) = store.syncState {
                    Text(message)
                        .font(AteFont.body(13))
                        .foregroundStyle(Theme.destructive)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("syncStatus")
                }
                WrapLayout(spacing: 8) {
                    Button("Sign in") { store.authSheet = .signIn }.buttonStyle(.ate(.primary, height: 40))
                        .accessibilityIdentifier("openSignIn")
                    Button("Create account") { store.authSheet = .signUp }.buttonStyle(.ate(.secondary, height: 40))
                        .accessibilityIdentifier("openSignUp")
                }
                if let p = store.pendingConfirmation {
                    Text("Waiting for you to confirm \(p).").font(AteFont.body(13)).foregroundStyle(Theme.mutedForeground)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardSurface(padding: 20)
        .alert("Delete your account?", isPresented: $confirmDelete) {
            Button("Continue", role: .destructive) { deleteText = ""; typeDelete = true }
            Button("Cancel", role: .cancel) {}
        } message: { Text("This permanently deletes your account, synced recipes, and shares created by this account. It can't be undone. Older anonymous shares may remain viewable until removed by request.") }
        .alert("Type DELETE to confirm", isPresented: $typeDelete) {
            TextField("DELETE", text: $deleteText).textInputAutocapitalization(.characters).accessibilityIdentifier("deleteConfirmField")
            Button("Delete account", role: .destructive) {
                guard deleteText == "DELETE" else { store.show("Account not deleted — you didn't type DELETE", error: true); return }
                deleting = true
                Task {
                    if let e = await store.deleteAccount() { store.show(e.message, error: true) }
                    deleting = false
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Your recipes on this iPhone will be removed too.") }
    }
}
