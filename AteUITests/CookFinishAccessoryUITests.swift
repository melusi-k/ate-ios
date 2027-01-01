import XCTest

/// Same pushed one-step host that exposed the overlap on Duo. Also selected by
/// the ordinary account-cooking worker; not hidden behind the Duo opt-in skip.
final class CookFinishAccessoryUITests: XCTestCase {
    private var app: XCUIApplication!
    /// Host path the app writes its main-actor heartbeat rows to (simulator processes
    /// share the host filesystem). Read once at teardown; never an accessibility query.
    private static var stallDiagnosticsPath: String {
        NSTemporaryDirectory() + "cook-finish-stall-diag.txt"
    }
    /// Drains the app-side sampler into the xcodebuild log. One bounded local file read:
    /// it can neither hang nor fail a test whose app never wrote the file.
    private func drainStallDiagnostics() {
        guard let data = FileManager.default.contents(atPath: Self.stallDiagnosticsPath),
              let text = String(data: data, encoding: .utf8), !text.isEmpty else { return }
        for row in text.split(separator: "\n") { print("QA-DIAG \(row)") }
    }
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication()
        try? FileManager.default.removeItem(atPath: Self.stallDiagnosticsPath)
        // Diagnostics only (#138): arm the app-side main-actor heartbeat so the lane log
        // records whether the app is servicing work, and with what CPU, while the finish
        // accessory wait is running. Inert unless these arguments are passed.
        app.launchArguments = ["-UITesting", "-qaResetCookingHistory", "-qaCookJournalHost", "-qaCookJournalNavigation",
                               "-qaAccountJourneyAnimationDiagnostic",
                               "-qaCookStallDiagnosticsPath", Self.stallDiagnosticsPath]
        app.launch()
    }
    override func tearDown() {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = "cook-finish-accessory-final-state"; attachment.lifetime = .keepAlways; add(attachment)
        // Post-hoc only, after the verdict is already recorded: one read of the state the
        // wait ended in. Sampling during the wait would perturb the race being measured.
        let finish = app.buttons["cookFinish"]
        let mini = app.buttons["cookSessionMiniPlayer"]
        let finishExists = finish.exists
        let finishHittable = finishExists ? finish.isHittable : false
        let finishFrame = finishExists ? finish.frame : .zero
        let miniExists = mini.exists
        let miniFrame = miniExists ? mini.frame : .zero
        print("QA-DIAG final-state finish_exists=\(finishExists) finish_hittable=\(finishHittable) finish_maxY=\(finishFrame.maxY) mini_exists=\(miniExists) mini_minY=\(miniFrame.minY)")
        drainStallDiagnostics()
        XCUIDevice.shared.orientation = .portrait
        app.terminate()
    }
    private func assertAndFinish(landscape: Bool) {
        let finish = app.buttons["cookFinish"]
        XCTAssertTrue(finish.waitForExistence(timeout: 20))
        if landscape { XCUIDevice.shared.orientation = .landscapeLeft }
        let mini = app.buttons["cookSessionMiniPlayer"]
        XCTAssertTrue(mini.waitForExistence(timeout: 10), "Retain the actual accessory state that caused the bug")
        let clear = NSPredicate { _, _ in
            finish.exists && finish.isHittable && finish.frame.height > 0 && finish.frame.maxY <= mini.frame.minY
        }
        #if DEBUG
        if !landscape { ReturnBoundaryReceipt.capture(app, phase: "cook-portrait-before-clear-query") }
        #endif
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: clear, object: finish)], timeout: 10), .completed)
        #if DEBUG
        if !landscape { ReturnBoundaryReceipt.capture(app, phase: "cook-portrait-after-clear-query") }
        #endif
        XCTAssertEqual(app.buttons.matching(identifier: "cookFinish").count, 1)
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = landscape ? "cook-finish-clear-of-resume-landscape" : "cook-finish-clear-of-resume-portrait"
        attachment.lifetime = .keepAlways; add(attachment)
        finish.tap()
        XCTAssertTrue(app.staticTexts["cookCompletion.recorded"].waitForExistence(timeout: 10), "The actual Finish tap must record completion, not open Resume")
    }
    func testPushedFinishAboveResumeAccessoryPortrait() { assertAndFinish(landscape: false) }
    func testPushedFinishAboveResumeAccessoryLandscape() { assertAndFinish(landscape: true) }
}
