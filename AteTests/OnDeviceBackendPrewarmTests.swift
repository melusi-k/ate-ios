#if canImport(FoundationModels)
import FoundationModels
import XCTest
@testable import Ate

/// The warm-up load behind OnDeviceBackend.prewarm() blocks for seconds (session creation plus
/// model load): on CI run 46302636885 it held the main actor for 14.5s while the Add recipe
/// sheet was open, stretching one title query to 30.2s. These tests pin the scheduling contract
/// only (off the calling actor, single-flight, gated); they never exercise a real model.
@available(iOS 26.0, *)
final class OnDeviceBackendPrewarmTests: XCTestCase {
    /// Mutation box shared with the @Sendable load closure, which runs off the main actor.
    private final class LoadRecord: @unchecked Sendable {
        private let lock = NSLock()
        private var calls = 0
        private var onMainThread = false
        func record(onMain: Bool) {
            lock.lock(); defer { lock.unlock() }
            calls += 1
            onMainThread = onMainThread || onMain
        }
        var snapshot: (calls: Int, ranOnMainThread: Bool) {
            lock.lock(); defer { lock.unlock() }
            return (calls, onMainThread)
        }
    }

    private var originalLoad: (@Sendable () async -> LanguageModelSession)?
    private var originalAvailable: (() -> Bool)?

    @MainActor
    override func setUp() {
        super.setUp()
        originalLoad = OnDeviceBackend.warmSessionLoad
        originalAvailable = OnDeviceBackend.prewarmIsAvailable
        OnDeviceBackend.resetPrewarmForTesting()
        OnDeviceBackend.prewarmIsAvailable = { true }
    }

    @MainActor
    override func tearDown() {
        if let originalLoad { OnDeviceBackend.warmSessionLoad = originalLoad }
        if let originalAvailable { OnDeviceBackend.prewarmIsAvailable = originalAvailable }
        OnDeviceBackend.resetPrewarmForTesting()
        super.tearDown()
    }

    @MainActor
    private func stubLoad(_ record: LoadRecord) {
        OnDeviceBackend.warmSessionLoad = {
            record.record(onMain: Thread.isMainThread)
            return LanguageModelSession()
        }
    }

    @MainActor
    func testPrewarmSchedulesTheBlockingLoadOffTheCallingActorAndPublishesOnMain() async {
        let record = LoadRecord()
        stubLoad(record)
        OnDeviceBackend.prewarm()
        XCTAssertEqual(record.snapshot.calls, 0, "the blocking load must not run inside prewarm() itself")
        for _ in 0..<10_000 where record.snapshot.calls == 0 { await Task.yield() }
        XCTAssertEqual(record.snapshot.calls, 1, "the scheduled load never ran")
        XCTAssertFalse(record.snapshot.ranOnMainThread, "the blocking load ran on the main thread")
        XCTAssertTrue(OnDeviceBackend.prewarmSessionIsReady, "the warmed session was not published on the main actor")
    }

    @MainActor
    func testConcurrentPrewarmCallsScheduleOnlyOneLoad() async {
        let record = LoadRecord()
        stubLoad(record)
        OnDeviceBackend.prewarm()
        OnDeviceBackend.prewarm()
        for _ in 0..<10_000 where record.snapshot.calls == 0 { await Task.yield() }
        for _ in 0..<1_000 where !OnDeviceBackend.prewarmSessionIsReady { await Task.yield() }
        XCTAssertEqual(record.snapshot.calls, 1, "overlapping prewarm() calls must share one load")
        XCTAssertTrue(OnDeviceBackend.prewarmSessionIsReady)
    }

    @MainActor
    func testUnavailableModelSchedulesNoLoad() async {
        let record = LoadRecord()
        stubLoad(record)
        OnDeviceBackend.prewarmIsAvailable = { false }
        OnDeviceBackend.prewarm()
        for _ in 0..<1_000 { await Task.yield() }
        XCTAssertEqual(record.snapshot.calls, 0, "an unavailable model must not schedule a load")
        XCTAssertFalse(OnDeviceBackend.prewarmSessionIsReady)
    }
}
#endif
