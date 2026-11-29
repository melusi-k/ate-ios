import XCTest
@testable import Ate

/// #498 payload-version fixtures through the sync merge: old, new and malformed
/// rows fail safe, skipped rows are counted and surfaced, and a decode failure
/// never deletes or overwrites local data.
final class SyncMergePublishSafetyTests: XCTestCase {
    private func row(_ json: String, id: String) -> SyncRecord {
        SyncRecord(user_id: "owner-a", kind: "recipe", id: id, data: AnyJSON(Data(json.utf8)), updated_at: 100, deleted: false)
    }

    func testStrictPublishDecodeCountsAndSurfacesEveryUndecodableRow() throws {
        let good = Data(#"{"id":"a","title":"Soup"}"#.utf8)
        let bad = Data("[]".utf8)
        XCTAssertEqual(try SyncMerge.decodeAll(RecipeCard.self, ["a": good, "b": good]).count, 2)
        for (rows, expected) in [(["a": good, "b": bad], 1), (["b": bad, "c": bad], 2)] {
            XCTAssertThrowsError(try SyncMerge.decodeAll(RecipeCard.self, rows)) {
                guard let skipped = $0 as? SyncPayloadSafety.Unmergeable else { return XCTFail("wrong error: \($0)") }
                XCTAssertEqual(skipped.count, expected)
                XCTAssertTrue(skipped.errorDescription?.contains("\(expected)") == true)
            }
        }
        XCTAssertThrowsError(try SyncMerge.decodeAll(ShoppingItem.self, ["s": bad])) {
            XCTAssertEqual(($0 as? SyncPayloadSafety.Unmergeable)?.count, 1)
        }
    }

    @MainActor
    func testLegacyAndAdditivePayloadsMergeWithoutTouchingExistingLocalData() async throws {
        let harness = StoreHarness()
        defer { harness.close() }
        let local = RecipeCard(id: "local", title: "Keep soup")
        harness.store.recipes = [local]
        harness.sync.rows = [
            SyncRecord(user_id: "owner-a", kind: "recipe", id: "legacy",
                       data: AnyJSON(Data(#"{"id":"legacy","title":"Old soup"}"#.utf8)), updated_at: 100, deleted: false),
            SyncRecord(user_id: "owner-a", kind: "recipe", id: "future",
                       data: AnyJSON(Data(#"{"id":"future","title":"New soup","servings":2,"ingredients":[],"steps":[],"futureOptional":"kept-compatible"}"#.utf8)),
                       updated_at: 100, deleted: false)
        ]
        await harness.store.syncNow()
        guard case .synced = harness.store.syncState else {
            return XCTFail("compatible old/new payloads must sync: \(harness.store.syncState)")
        }
        XCTAssertTrue(harness.store.recipes.contains(local))
        XCTAssertTrue(harness.store.recipes.contains { $0.id == "legacy" && $0.title == "Old soup" })
        XCTAssertTrue(harness.store.recipes.contains { $0.id == "future" && $0.title == "New soup" })
    }

    @MainActor
    func testUnencodableLocalRowHitsEncodeGuardAndPausesBeforeAnyChange() async throws {
        let harness = StoreHarness()
        defer { harness.close() }
        let goodRecipe = RecipeCard(id: "keep", title: "Keep soup")
        let goodItem = ShoppingItem(id: "good", name: "Beans", quantity: 1, unit: "bag")
        var corrupted = ShoppingItem(id: "corrupt", name: "Rice", quantity: 2, unit: "kg")
        corrupted.quantity = .infinity   // JSONEncoder's default strategy throws on non-finite floats
        harness.store.recipes = [goodRecipe]
        harness.store.shopping = [goodItem, corrupted]
        // A valid, empty receipt: the remote preflight passes, so the pause can
        // only come from the new local encode guard.
        harness.sync.rows = []
        await harness.store.syncNow()
        guard case .failed(let message) = harness.store.syncState else {
            return XCTFail("unencodable local row must pause the sync: \(harness.store.syncState)")
        }
        XCTAssertTrue(message.contains("1"), "skipped count must be surfaced: \(message)")
        XCTAssertTrue(message.contains("could not be safely merged"), "new error wording: \(message)")
        XCTAssertEqual(harness.store.recipes, [goodRecipe])
        XCTAssertEqual(harness.store.shopping, [goodItem, corrupted])
        XCTAssertEqual(harness.sync.pushes, 0)
    }

    @MainActor
    func testOneIncompatibleRowPausesWholeReceiptAndKeepsEveryLocalValue() async throws {
        let harness = StoreHarness()
        defer { harness.close() }
        let local = RecipeCard(id: "keep", title: "Keep soup")
        let item = ShoppingItem(id: "s", name: "Beans", quantity: 1, unit: "bag")
        harness.store.recipes = [local]
        harness.store.shopping = [item]
        harness.sync.rows = [
            SyncRecord(user_id: "owner-a", kind: "recipe", id: "new-good",
                       data: AnyJSON(Data(#"{"id":"new-good","title":"Good"}"#.utf8)), updated_at: 100, deleted: false),
            SyncRecord(user_id: "owner-a", kind: "recipe", id: "bad",
                       data: AnyJSON(Data("[]".utf8)), updated_at: 100, deleted: false)
        ]
        await harness.store.syncNow()
        guard case .failed(let message) = harness.store.syncState else {
            return XCTFail("incompatible receipt must pause the sync: \(harness.store.syncState)")
        }
        XCTAssertTrue(message.contains("1 incompatible server row"))
        // Atomicity: the valid row in the same receipt is not merged either,
        // and no partial remote state overwrote local truth.
        XCTAssertEqual(harness.store.recipes, [local])
        XCTAssertEqual(harness.store.shopping, [item])
        XCTAssertEqual(harness.sync.pushes, 0)
    }
}

/// Minimal signed-in store over a stub transport, mirroring the lifecycle
/// harness in ShoppingLiveSyncTests with host keychain/defaults restored.
@MainActor
private final class StoreHarness {
    final class StubSync: SyncService {
        var rows: [SyncRecord] = []
        var pushes = 0
        func pull(session: AuthSession) async throws -> [SyncRecord] { rows }
        func push(_ records: [SyncRecord], session: AuthSession) async throws { pushes += 1 }
    }
    let sync = StubSync()
    let store: AppStore
    private let savedMeta: Data?
    private let savedSession: Data?
    init() {
        savedMeta = UserDefaults.standard.data(forKey: "ate.sync.v1")
        savedSession = Keychain.load(account: "session")
        UserDefaults.standard.removeObject(forKey: "ate.sync.v1")
        Keychain.save(nil, account: "session")
        store = AppStore(context: nil, backend: MockBackend(), injectedAuth: MockAuth(), injectedSync: sync)
        store.session = AuthSession(accessToken: "fixture", refreshToken: "fixture",
                                    expiresAt: 4_000_000_000, userID: "owner-a", email: "a@example.test")
    }
    func close() {
        store.session = nil
        UserDefaults.standard.set(savedMeta, forKey: "ate.sync.v1")
        Keychain.save(savedSession, account: "session")
    }
}
