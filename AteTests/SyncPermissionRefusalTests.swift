import XCTest
@testable import Ate

/// #697: the server refusing the write is not the session expiring.
///
/// The dangerous case is a permission refusal (HTTP 403, body code 42501) reported as an
/// expired session: that path clears the stored session and puts a sign-out dialog offering
/// "remove local data" in front of the cook, which destroys recipes that exist only on this
/// device. Signing in again cannot fix a refused grant, so the loop repeats on every save.
///
/// Both directions are driven through the real service and the real `syncNow`; only the HTTP
/// boundary is injected, the seam `AccountDataResetService` already has.
@MainActor
final class SyncPermissionRefusalTests: XCTestCase {
    private static let permissionBody = #"{"code":"42501","message":"permission denied for table user_recipes"}"#
    private static let expiredBody = #"{"code":"PGRST301","message":"JWT expired"}"#

    private var savedMeta: Data?
    private var savedSession: Data?
    private var stores: [AppStore] = []

    override func setUp() {
        savedMeta = UserDefaults.standard.data(forKey: "ate.sync.v1")
        savedSession = Keychain.load(account: "session")
        UserDefaults.standard.removeObject(forKey: "ate.sync.v1")
    }

    override func tearDown() {
        for store in stores { store.session = nil }
        stores = []
        if let savedMeta { UserDefaults.standard.set(savedMeta, forKey: "ate.sync.v1") }
        else { UserDefaults.standard.removeObject(forKey: "ate.sync.v1") }
        Keychain.save(savedSession, account: "session")
    }

    private func http(_ code: Int, _ body: String) -> (Data, URLResponse) {
        (Data(body.utf8), HTTPURLResponse(url: URL(string: "https://example.test")!,
                                          statusCode: code, httpVersion: nil, headerFields: nil)!)
    }

    private func service(_ code: Int, _ body: String) -> AccountDataResetService {
        AccountDataResetService(baseURL: URL(string: "https://example.test")!, key: "anon",
                                perform: { [body] _ in self.http(code, body) })
    }

    private func session() -> AuthSession {
        AuthSession(accessToken: "fixture", refreshToken: "fixture",
                    expiresAt: 4_000_000_000, userID: "owner-a", email: "a@example.test")
    }

    private func record() -> SyncRecord {
        SyncRecord(user_id: "owner-a", kind: "recipe", id: "r1",
                   data: AnyJSON(Data(#"{"title":"Soup"}"#.utf8)), updated_at: 1, deleted: false)
    }

    private final class RefusingSync: SyncService {
        var failure: Error?
        var pushes = 0
        func snapshot(session: AuthSession) async throws -> SyncSnapshot { SyncSnapshot(generation: 0, rows: []) }
        func push(_ records: [SyncRecord], generation: Int64, session: AuthSession) async throws {
            pushes += 1
            if let failure { throw failure }
        }
    }

    private func make(_ transport: RefusingSync) -> AppStore {
        let store = AppStore(context: nil, backend: MockBackend(), injectedAuth: MockAuth(), injectedSync: transport)
        store.session = session()
        stores.append(store)
        return store
    }

    // MARK: the mapping

    func testPermissionRefusalIsItsOwnFailureNotASessionExpiry() async {
        let svc = service(403, Self.permissionBody)
        do {
            try await svc.putRecipe(session: session(), callerGeneration: 0, kind: "recipe", id: "r1",
                                    data: Data(#"{"title":"Soup"}"#.utf8), updatedAt: 1, deleted: false)
            XCTFail("A refused write must not be reported as success")
        } catch let e as ResetRPCError {
            XCTAssertEqual(e, .permissionDenied("permission denied for table user_recipes"),
                           "403 with body code 42501 is the grant refusing the write")
            XCTAssertEqual(SyncError(e), .permissionDenied("permission denied for table user_recipes"))
        } catch {
            XCTFail("unexpected error \(error)")
        }
    }

    func testGenuine401KeepsTheSessionExpiredMapping() async {
        let svc = service(401, Self.expiredBody)
        do {
            try await svc.putRecipe(session: session(), callerGeneration: 0, kind: "recipe", id: "r1",
                                    data: Data(#"{"title":"Soup"}"#.utf8), updatedAt: 1, deleted: false)
            XCTFail("An expired session must not be reported as success")
        } catch let e as ResetRPCError {
            XCTAssertEqual(e, .unauthorized, "a 401 is the token, not the grant")
            XCTAssertEqual(SyncError(e), .unauthorized)
        } catch {
            XCTFail("unexpected error \(error)")
        }
    }

    func testRealPushPathSurfacesThePermissionRefusalAsItsOwnError() async {
        let sync = SupabaseSync(baseURL: URL(string: "https://example.test")!, key: "anon",
                                rpc: service(403, Self.permissionBody))
        do {
            try await sync.push([record()], generation: 0, session: session())
            XCTFail("A refused write must not be reported as success")
        } catch {
            XCTAssertEqual(error as? SyncError, .permissionDenied("permission denied for table user_recipes"))
        }
    }

    // MARK: the consequence

    func testSyncNowKeepsTheSessionAndTheLibraryWhenTheWriteIsRefused() async {
        let transport = RefusingSync()
        transport.failure = SyncError.permissionDenied("permission denied for table user_recipes")
        let store = make(transport)
        store.recipes = [RecipeCard(id: "only-here", title: "Soup that exists only on this phone")]

        await store.syncNow()

        XCTAssertEqual(transport.pushes, 1, "the refusal came from the write itself")
        XCTAssertNotNil(store.session, "a refused write must never clear the session")
        XCTAssertFalse(store.sessionExpired, "and must never claim the session expired")
        XCTAssertTrue(store.recipes.contains { $0.id == "only-here" },
                      "local-only recipes stay: this path clears nothing")
        guard case .failed(let message) = store.syncState else {
            return XCTFail("the refusal must be visible, not silent")
        }
        XCTAssertEqual(message, SyncError.permissionDenied("x").errorDescription)
        XCTAssertFalse(message.lowercased().contains("session expired"), "never tell the cook their session died")
        XCTAssertFalse(message.lowercased().contains("sign in again"), "signing in cannot fix a refused grant")
    }

    func testSyncNowStillExpiresTheSessionOnAGenuine401() async {
        let transport = RefusingSync()
        transport.failure = SyncError.unauthorized
        let store = make(transport)
        store.recipes = [RecipeCard(id: "only-here", title: "Soup that exists only on this phone")]

        await store.syncNow()

        XCTAssertNil(store.session, "a genuine 401 still clears the session")
        XCTAssertTrue(store.sessionExpired, "and still says so")
        XCTAssertEqual(store.syncState, .failed(AppStore.sessionExpiredMessage),
                       "the existing session-expired behaviour is unchanged")
        XCTAssertTrue(store.recipes.contains { $0.id == "only-here" },
                      "expiring the session keeps the local library, as before")
    }
}
