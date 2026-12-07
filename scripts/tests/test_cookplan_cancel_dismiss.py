"""Guard: cancelling a saved cooking plan never waits on notification XPC before dismissing."""
import hashlib
import unittest
from pathlib import Path
from cookplan_cancel_dismiss_delta import PINS, restore
ROOT = Path(__file__).resolve().parents[2]
SHEET = 'Ate/Views/CookPlanSheet.swift'
SERVICE = 'Ate/Services/CookPlanNotifications.swift'
TESTS = ['testCancelCommitsLocallyAndReturnsBeforeSuspendedOSRead',
         'testCancelReportsRetainedReminderWithoutRestoringThePlan',
         'testCancelCleanupStaysOrderedBeforeLaterReenable',
         'testFailedLocalCancelQueuesNoRemovalAndThrows']

class CookPlanCancelDismissTests(unittest.TestCase):
    def test_exact_inverse_passthrough_and_mutants_fail_closed(self):
        for path, c in PINS.items():
            live = (ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(live).hexdigest(), c['current_sha256'], path)
            parent = restore(path, live)
            self.assertEqual(hashlib.sha256(parent).hexdigest(), c['parent_sha256'], path)
            self.assertEqual(restore(path, parent), parent)
            self.assertEqual(restore(path, live.decode()).encode(), parent)
            for mutant in [live + b'// unrelated', live[:-1], live.replace(c['fragments'][-1][1].encode(), b'// mutated', 1)]:
                with self.assertRaises(AssertionError):
                    restore(path, mutant)
        self.assertEqual(restore('project.yml', b'x'), b'x')

    def test_cancel_has_no_notification_await_and_dismisses_after_local_commit(self):
        sheet = (ROOT / SHEET).read_text()
        body = sheet.split('private func cancel() {', 1)[1]
        self.assertNotIn('await ', body)
        self.assertNotIn('Task {', body)
        self.assertNotIn('busy = true', body)
        for token in ['cancelCommitted(recipeID: recipeID, store: store.cookPlanStore)', 'store.show("Cooking plan cancelled")', 'dismiss()']:
            self.assertIn(token, body)
        self.assertLess(body.index('cancelCommitted('), body.index('dismiss()'))
        self.assertIn('problem = "The cooking plan could not be cancelled. Try again."', body)
        # The UI test's strict 10 second dismissal assertion is unchanged.
        ui = (ROOT / 'AteUITests/CookPlanUITests.swift').read_text()
        self.assertIn('XCTAssertTrue(reminder.waitForNonExistence(timeout: 10), "Cancel must dismiss the saved plan sheet before reopening")', ui)

    def test_cancel_committed_is_local_first_ordered_and_reports_failure(self):
        service = (ROOT / SERVICE).read_text()
        fn = service.split('func cancelCommitted(', 1)[1].split('    private func removeAndVerify', 1)[0]
        order = ['try store.cancel(recipeID: recipeID)', 'let removal = enqueue', 'try await removal.value', 'onRemovalFailure()']
        idx = [fn.index(t) for t in order]
        self.assertEqual(idx, sorted(idx))
        self.assertNotIn('permission(', fn)
        self.assertNotIn('allowed(', fn)
        # The original awaited cancel remains for recipe deletion and tests.
        self.assertIn('func cancel(recipeID: String) async throws {', service)

    def test_native_cases_exist_and_count_evidence(self):
        native = (ROOT / 'AteTests/CookPlanCancelDismissTests.swift').read_text()
        for name in TESTS:
            self.assertEqual(native.count('func ' + name + '('), 1, name)
        self.assertEqual(native.count('func test'), 4)
        self.assertNotIn('Task.yield', native)
        self.assertNotIn('Task.sleep', native)

if __name__ == '__main__':
    unittest.main()
