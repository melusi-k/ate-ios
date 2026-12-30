import XCTest
@testable import Ate

/// Cancelling a saved cooking plan commits locally and registers ordered reminder cleanup
/// before returning, so the sheet never waits on notification XPC to dismiss.
@MainActor
final class CookPlanCancelDismissTests: XCTestCase {
    private func makeStore() throws -> (CookPlanStore, UserDefaults, String) {
        let suite = "cookplan.cancel-commit.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        return (CookPlanStore(defaults: defaults), defaults, suite)
    }
    private func plan(reminder: Bool) -> CookPlan {
        CookPlan(recipeID: "r1", scheduledAt: Date().addingTimeInterval(3600),
                 timeZoneID: "Africa/Johannesburg", reminderRequested: reminder)
    }

    func testCancelCommitsLocallyAndReturnsBeforeSuspendedOSRead() async throws {
        let (store, defaults, suite) = try makeStore()
        defer { defaults.removePersistentDomain(forName: suite) }
        let saved = plan(reminder: true)
        try store.save(saved)
        let client = CookPlanFakeNotificationClient(); client.suspendPending = true
        client.ids.insert(saved.reminderID)
        let adapter = CookPlanNotifications(client: client)
        let suspended = expectation(description: "OS read remains suspended after local cancel")
        client.onPending = { suspended.fulfill() }
        var failed = false
        let cleanup = try adapter.cancelCommitted(recipeID: saved.recipeID, store: store) { failed = true }
        // Synchronous return lets the real sheet dismiss before ANY notification await.
        XCTAssertEqual(try store.plans(), [])
        XCTAssertEqual(client.permissionReads, 0)
        await fulfillment(of: [suspended], timeout: 2)
        XCTAssertFalse(failed)
        client.suspendPending = false; client.pendingContinuation?.resume()
        await cleanup.value
        XCTAssertFalse(failed)
        XCTAssertEqual(client.ids, ["ate.timer.keep"])
    }

    func testCancelReportsRetainedReminderWithoutRestoringThePlan() async throws {
        let (store, defaults, suite) = try makeStore()
        defer { defaults.removePersistentDomain(forName: suite) }
        let saved = plan(reminder: true)
        try store.save(saved)
        let client = CookPlanFakeNotificationClient(); client.refuseRemoval = true
        client.ids.insert(saved.reminderID)
        let adapter = CookPlanNotifications(client: client)
        var reported = false
        let cleanup = try adapter.cancelCommitted(recipeID: saved.recipeID, store: store) { reported = true }
        XCTAssertEqual(try store.plans(), [])
        await cleanup.value
        XCTAssertTrue(reported, "Retained OS reminder must be reported, not a false success")
        XCTAssertTrue(client.ids.contains(saved.reminderID))
        XCTAssertEqual(try store.plans(), [], "A failed OS cleanup never resurrects the cancelled plan")
    }

    func testCancelCleanupStaysOrderedBeforeLaterReenable() async throws {
        let (store, defaults, suite) = try makeStore()
        defer { defaults.removePersistentDomain(forName: suite) }
        let on = plan(reminder: true)
        try store.save(on)
        let client = CookPlanFakeNotificationClient(); client.suspendAdd = true
        let adapter = CookPlanNotifications(client: client)
        let started = expectation(description: "old add suspended")
        client.onAdd = { started.fulfill() }
        let recipes = [RecipeCard(id: on.recipeID, title: "Soup")]
        let oldAdd = Task { try await adapter.reconcile(plans: [on], recipes: recipes) }
        await fulfillment(of: [started], timeout: 2)
        let cleanup = try adapter.cancelCommitted(recipeID: on.recipeID, store: store) { XCTFail("Removal failed") }
        client.suspendAdd = false
        let reenable = Task { try await adapter.reconcile(plans: [on], recipes: recipes) }
        client.continuation?.resume()
        try await oldAdd.value
        await cleanup.value
        try await reenable.value
        XCTAssertEqual(client.ids, ["ate.timer.keep", on.reminderID], "Old cancel cleanup cannot erase newer ON intent")
    }

    func testFailedLocalCancelQueuesNoRemovalAndThrows() async throws {
        let (store, defaults, suite) = try makeStore()
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("not plan data", forKey: CookPlanStore.storageKey)
        let client = CookPlanFakeNotificationClient()
        client.ids.insert(plan(reminder: true).reminderID)
        let adapter = CookPlanNotifications(client: client)
        XCTAssertThrowsError(try adapter.cancelCommitted(recipeID: "r1", store: store) { XCTFail("No cleanup was queued") })
        XCTAssertTrue(client.ids.contains(plan(reminder: true).reminderID), "Nothing is removed when the local cancel failed")
    }
}
