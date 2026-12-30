#if canImport(FoundationModels)
import FoundationModels
import XCTest
@testable import Ate

/// The warm-up load behind OnDeviceBackend.prewarm() can block for seconds, so it must not hold
/// the calling actor: on CI run 46302636885 the main actor was occupied 75.0-89.5s while the Add
/// recipe sheet was open, and this load is the leading hypothesis (unverified: no stack
/// attribution exists, and the fast later generation does not prove a warmed session was used).
/// These tests pin the scheduling contract only (off the calling actor, single-flight, gated);
/// they never exercise a real model. Completion is synchronized through a continuation gate and
/// the exposed warm task, never through timing.
@available(iOS 26.0, *)
final class OnDeviceBackendPrewarmTests: XCTestCase {
    /// Test-controlled gate for the injected load: records the calling thread, holds the load
    /// suspended until release(), and hands out continuation-based completion (no polling).
    private final class LoadControl: @unchecked Sendable {
        private let lock = NSLock()
        private var calls = 0
        private var onMainThread = false
        private var startedWaiters: [CheckedContinuation<Void, Never>] = []
        private var releaseWaiters: [CheckedContinuation<Void, Never>] = []
        private var released = false

        func recordStart(onMain: Bool) {
            lock.lock()
            calls += 1
            onMainThread = onMainThread || onMain
            let waiters = startedWaiters; startedWaiters = []
            lock.unlock()
            waiters.forEach { $0.resume() }
        }

        func waitUntilStarted() async {
            await withCheckedContinuation { cont in
                lock.lock()
                if calls > 0 { lock.unlock(); cont.resume() } else { startedWaiters.append(cont); lock.unlock() }
            }
        }

        func waitUntilReleased() async {
            await withCheckedContinuation { cont in
                lock.lock()
                if released { lock.unlock(); cont.resume() } else { releaseWaiters.append(cont); lock.unlock() }
            }
        }

        func release() {
            lock.lock()
            released = true
            let waiters = releaseWaiters; releaseWaiters = []
            lock.unlock()
            waiters.forEach { $0.resume() }
        }

        var snapshot: (calls: Int, ranOnMainThread: Bool) {
            lock.lock(); defer { lock.unlock() }
            return (calls, onMainThread)
        }
    }

    private var originalLoad: (@Sendable () async -> LanguageModelSession)?
    private var originalAvailable: (() -> Bool)?
    private var loadControl: LoadControl?

    @MainActor
    override func setUp() {
        super.setUp()
        originalLoad = OnDeviceBackend.warmSessionLoad
        originalAvailable = OnDeviceBackend.prewarmIsAvailable
        OnDeviceBackend.resetPrewarmForTesting()
        OnDeviceBackend.prewarmIsAvailable = { true }
    }

    @MainActor
    override func tearDown() async throws {
        // Unblock any still-suspended load, join the outstanding warm task so it cannot publish
        // into the next test, and only then reset the shared state.
        loadControl?.release()
        loadControl = nil
        await OnDeviceBackend.warmTask?.value
        if let originalLoad { OnDeviceBackend.warmSessionLoad = originalLoad }
        if let originalAvailable { OnDeviceBackend.prewarmIsAvailable = originalAvailable }
        OnDeviceBackend.resetPrewarmForTesting()
        try await super.tearDown()
    }

    @MainActor
    private func stubLoad(_ control: LoadControl) {
        loadControl = control
        OnDeviceBackend.warmSessionLoad = {
            control.recordStart(onMain: Thread.isMainThread)
            await control.waitUntilReleased()
            return LanguageModelSession()
        }
    }

    @MainActor
    func testPrewarmSchedulesTheBlockingLoadOffTheCallingActorAndPublishesOnMain() async {
        let control = LoadControl()
        stubLoad(control)
        OnDeviceBackend.prewarm()
        // Synchronous, same-actor: the scheduled task cannot have started before this line.
        XCTAssertEqual(control.snapshot.calls, 0, "the blocking load must not run inside prewarm() itself")
        await control.waitUntilStarted()
        XCTAssertFalse(OnDeviceBackend.prewarmSessionIsReady, "published before the suspended load returned")
        control.release()
        await OnDeviceBackend.warmTask?.value
        XCTAssertEqual(control.snapshot.calls, 1, "the scheduled load never ran")
        XCTAssertFalse(control.snapshot.ranOnMainThread, "the blocking load ran on the main thread")
        XCTAssertTrue(OnDeviceBackend.prewarmSessionIsReady, "the warmed session was not published on the main actor")
    }

    @MainActor
    func testConcurrentPrewarmCallsScheduleOnlyOneLoad() async {
        let control = LoadControl()
        stubLoad(control)
        OnDeviceBackend.prewarm()
        await control.waitUntilStarted()
        // The first load is actually suspended here; a second call must not start another.
        OnDeviceBackend.prewarm()
        control.release()
        await OnDeviceBackend.warmTask?.value
        XCTAssertEqual(control.snapshot.calls, 1, "overlapping prewarm() calls must share one load")
        XCTAssertTrue(OnDeviceBackend.prewarmSessionIsReady)
    }

    @MainActor
    func testUnavailableModelSchedulesNoLoad() async {
        let control = LoadControl()
        stubLoad(control)
        OnDeviceBackend.prewarmIsAvailable = { false }
        OnDeviceBackend.prewarm()
        XCTAssertNil(OnDeviceBackend.warmTask, "an unavailable model must not schedule a load")
        XCTAssertEqual(control.snapshot.calls, 0)
        XCTAssertFalse(OnDeviceBackend.prewarmSessionIsReady)
    }
}
#endif
