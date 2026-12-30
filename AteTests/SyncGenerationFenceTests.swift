import XCTest
@testable import Ate

/// The generation fence around the recipe write path (#679 review).
///
/// The dangerous case is not a write that is refused. It is a write that succeeds after the
/// account was cleared elsewhere, because that re-uploads the pre-reset library and undoes
/// the clear. These tests pin the refusal, the tombstone shape the RPC accepts, and the
/// error split that decides what the user is told.
@MainActor
final class SyncGenerationFenceTests: XCTestCase {
    private final class FencedSync: SyncService {
        var snapshotGeneration: Int64 = 0
        var rows: [SyncRecord] = []
        var pulls = 0
        var pushes = 0
        var pushed: [SyncRecord] = []
        var usedGeneration: Int64?
        var snapshotFailure: Error?
        func snapshot(session: AuthSession) async throws -> SyncSnapshot {
            pulls += 1
            if let snapshotFailure { throw snapshotFailure }
            return SyncSnapshot(generation: snapshotGeneration, rows: rows)
        }
        func push(_ records: [SyncRecord], generation: Int64, session: AuthSession) async throws {
            pushes += 1; pushed = records; usedGeneration = generation
        }
    }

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

    private func make(_ transport: FencedSync) -> AppStore {
        let store = AppStore(context: nil, backend: MockBackend(), injectedAuth: MockAuth(), injectedSync: transport)
        store.session = AuthSession(accessToken: "fixture", refreshToken: "fixture",
                                    expiresAt: 4_000_000_000, userID: "owner-a", email: "a@example.test")
        stores.append(store)
        return store
    }

    /// Seeds the persisted sync metadata with a generation this device already holds, which is
    /// the only state in which an advance can mean anything.
    private func seedHeldGeneration(_ generation: Int64) {
        let meta = """
        {"recipeStamps":{},"recipeTombs":{},"shopStamps":{},"shopTombs":{},"userID":"owner-a","cloudGeneration":\(generation)}
        """
        UserDefaults.standard.set(Data(meta.utf8), forKey: "ate.sync.v1")
    }

    private func seedTombstone(id: String, stamp: Double) {
        let meta = """
        {"recipeStamps":{},"recipeTombs":{"\(id)":\(stamp)},"shopStamps":{},"shopTombs":{},"userID":"owner-a","cloudGeneration":0}
        """
        UserDefaults.standard.set(Data(meta.utf8), forKey: "ate.sync.v1")
    }

    /// A snapshot that comes back at a higher generation than the one this device holds is the
    /// reset signal. Nothing may be uploaded, and the stored receipt must not move.
    func testGenerationAdvanceRefusesThePushAndKeepsTheHeldReceipt() async {
        seedHeldGeneration(0)
        let transport = FencedSync()
        let store = make(transport)
        store.recipes = [RecipeCard(id: "pre-reset", title: "Soup from before the clear")]
        transport.snapshotGeneration = 1
        transport.rows = []

        await store.syncNow()

        XCTAssertEqual(transport.pushes, 0, "a reset must never re-upload the pre-reset library")
        XCTAssertNil(transport.usedGeneration)
        guard case .failed(let message) = store.syncState else {
            return XCTFail("the refusal must be visible, not silent")
        }
        XCTAssertTrue(message.contains("cleared on another device"), message)
        XCTAssertTrue(store.recipes.contains { $0.id == "pre-reset" },
                      "local rows stay put: refusing the push is not a local erase")
        let stored = UserDefaults.standard.data(forKey: "ate.sync.v1").flatMap {
            try? JSONSerialization.jsonObject(with: $0) as? [String: Any]
        }
        XCTAssertEqual((stored?["cloudGeneration"] as? NSNumber)?.int64Value, 0,
                       "the held receipt must not move when the push is refused")
    }

    /// No receipt at all is normally first contact, and it must sync. The exception is the
    /// post-reset upgrade: only clear_account_data increments a generation, so a non-zero
    /// generation with an empty remote and a library here is a reset this device has not
    /// recorded yet. That one refuses. It is also the case the switch in sync() used to
    /// swallow with an earlier, unconditional arm, so this test is what keeps it real.
    func testNoReceiptPostResetUpgradeRefusesInsteadOfUploadingTheLibrary() async {
        UserDefaults.standard.removeObject(forKey: "ate.sync.v1")
        let transport = FencedSync()
        let store = make(transport)
        store.recipes = [RecipeCard(id: "pre-reset", title: "Soup from before the clear")]
        transport.snapshotGeneration = 3
        transport.rows = []

        await store.syncNow()

        XCTAssertEqual(transport.pushes, 0, "a post-reset upgrade must not re-upload the library")
        XCTAssertNil(transport.usedGeneration)
        guard case .failed(let message) = store.syncState else {
            return XCTFail("the refusal must be visible, not silent")
        }
        XCTAssertTrue(message.contains("cleared on another device"), message)
        XCTAssertTrue(store.recipes.contains { $0.id == "pre-reset" },
                      "local rows stay put: refusing the push is not a local erase")
    }

    /// The same shape with nothing on either side is first contact, not a reset. Without this
    /// the refusal above could be made to pass by refusing everything.
    func testNoReceiptEmptyLibraryIsFirstContactAndIsNotReportedAsAReset() async {
        UserDefaults.standard.removeObject(forKey: "ate.sync.v1")
        let transport = FencedSync()
        let store = make(transport)
        transport.snapshotGeneration = 3
        transport.rows = []

        await store.syncNow()

        if case .failed(let message) = store.syncState {
            XCTFail("first contact with an empty library must adopt, not refuse: \(message)")
        }
    }

    /// The same generation is the ordinary case and must still push, at exactly that generation.
    func testSameGenerationPushesAtTheHeldGeneration() async {
        seedHeldGeneration(0)
        let transport = FencedSync()
        let store = make(transport)
        store.recipes = [RecipeCard(id: "local", title: "Local soup")]
        transport.snapshotGeneration = 0

        await store.syncNow()

        XCTAssertEqual(transport.pushes, 1)
        XCTAssertEqual(transport.usedGeneration, 0, "the push must carry the generation the merge saw")
    }

    /// Deletes ride the same push as tombstones: deleted = true and no payload. That is the
    /// shape put_user_recipe accepts, and losing it would make deletes reappear.
    func testLocalDeleteReachesThePushAsATombstoneWithNoPayload() async {
        seedHeldGeneration(0)
        let transport = FencedSync()
        let store = make(transport)
        store.recipes = [RecipeCard(id: "gone", title: "Delete me")]
        transport.snapshotGeneration = 0
        transport.rows = [SyncRecord(user_id: "owner-a", kind: "recipe", id: "gone",
                                     data: nil, updated_at: 1_000, deleted: true)]
        store.recipes = []
        // A delete is recorded as a tombstone stamp. Seeding one newer than the server's row is
        // what makes the merge produce a pushDelete, which is the path this test is about.
        seedTombstone(id: "gone", stamp: 2_000)

        await store.syncNow()

        let tombstone = transport.pushed.first { $0.id == "gone" }
        XCTAssertNotNil(tombstone, "a local delete must produce a pushed tombstone, not silence")
        XCTAssertEqual(tombstone?.deleted, true)
        XCTAssertNil(tombstone?.data, "a tombstone carries no payload")
        XCTAssertEqual(transport.usedGeneration, 0)
    }

    /// 42501 also means "Authentication required" in this contract, so it must never be turned
    /// into an update instruction. Only a missing RPC is a contract mismatch.
    func testErrorMappingKeepsAuthenticationOutOfTheContractMessage() {
        XCTAssertEqual(SyncError(.unauthorized), .unauthorized)
        XCTAssertEqual(SyncError(.staleGeneration), .staleGeneration)
        XCTAssertEqual(SyncError(.contractMissing), .contractMismatch(nil))
        if case .unauthorized = SyncError(.http(42501, nil)) {} else {
            XCTFail("an unmapped 42501 body must not become a contract mismatch")
        }
        guard let contract = SyncError(.contractMissing).errorDescription else {
            return XCTFail("missing copy")
        }
        XCTAssertTrue(contract.contains("needs an update"), contract)
        guard let auth = SyncError(.unauthorized).errorDescription else { return XCTFail("missing copy") }
        XCTAssertTrue(auth.contains("Sign in again"), auth)
    }
}
