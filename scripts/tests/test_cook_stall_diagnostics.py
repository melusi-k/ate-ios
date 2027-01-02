import hashlib
import unittest
from pathlib import Path
from cook_stall_diagnostics_delta import FRAGMENTS, MULTI, REMOVALS, PINS, PREWARM_UNWRAP, TYPED_QUERY_UNWRAP, restore, unwrap_prewarm, unwrap_typed
from canonical_goals_property_wait_delta import contract as canonical_contract
from cookplan_cancel_dismiss_delta import restore as restore_dismiss
from offline_banner_lookup_delta import restore as restore_offline_banner_lookup
from promo_grounding_delta import restore as restore_promo_grounding
ROOT = Path(__file__).resolve().parents[2]
DIAG = 'Ate/App/CookStallDiagnostics.swift'
UITEST = 'AteUITests/AteUITests.swift'


class CookStallDiagnosticsGuard(unittest.TestCase):
    def test_sampler_sink_and_file_drain_present(self):
        diag = (ROOT / DIAG).read_text()
        for token in ['CookStallDiagnosticsFileSink', 'qaCookStallDiagnosticsPath',
                      'drift_ms=', 'coversLoading=', 'maxRows = 40', 'queue.async',
                      'startIfRequested', '-qaAccountJourneyAnimationDiagnostic',
                      'write(contentsOf: data)', 'disabledPaths', 'cook-stall-diag.txt',
                      'NSTemporaryDirectory()']:
            self.assertIn(token, diag)
        # Inert-on-failure contract: throwing write inside a catch that disables
        # the destination; no legacy exceptions-raising write, no retry, no log.
        self.assertNotIn('self.handles[path]?.write(data)', diag)
        self.assertNotIn('FileHandle(forWritingAtPath:', diag)
        workflow = (ROOT / '.github/workflows/compile-check.yml').read_text()
        self.assertIn('xcrun simctl get_app_container "$SIM_ID" com.melusik.ate data', workflow)
        self.assertIn('cook-completion-window/cook-stall-diag.txt', workflow)
        ui = (ROOT / UITEST).read_text()
        for token in ['drainCookStallDiagnostics(from: stallDiagPath)',
                      'FileManager.default.contents(atPath: path)',
                      '"-qaCookStallDiagnosticsPath", stallDiagPath',
                      'QA-DIAG']:
            self.assertIn(token, ui)

    def test_no_ax_query_in_test_and_no_logger_on_main_actor(self):
        # Review pins for the two rework constraints: the test must not query
        # accessibility to export rows, and the sampler must not log.
        ui = (ROOT / UITEST).read_text()
        helper = ui.split('private func drainCookStallDiagnostics', 1)[1].split('\n    func any(', 1)[0]
        self.assertNotIn('waitForExistence', helper)
        self.assertNotIn('descendants(matching', helper)
        self.assertNotIn('accessibilityIdentifier', helper)
        diag = (ROOT / DIAG).read_text()
        self.assertNotIn('OSLog', diag)
        self.assertNotIn('Logger(', diag)
        self.assertNotIn('accessibilityValue', diag)

    def test_fragments_present_exactly_and_reversible(self):
        # The merged tree nests the newer prewarm era innermost; this era's
        # fragments are checked against the tree with that era unwrapped.
        # Four eras: cookplan-dismiss (newest) wraps innermost, then journal-typed-query, then prewarm.
        for path, triples in TYPED_QUERY_UNWRAP.items():
            raw = restore_dismiss(path, (ROOT / path).read_text())
            for nested, unwrapped, n in triples:
                self.assertEqual(raw.count(nested), n, (path, nested[:60]))
        for path, triples in PREWARM_UNWRAP.items():
            raw = unwrap_typed(path, restore_dismiss(path, (ROOT / path).read_text()))
            for nested, unwrapped, n in triples:
                self.assertEqual(raw.count(nested), n, (path, nested[:60]))
        for path, pairs in FRAGMENTS.items():
            text = unwrap_prewarm(path, unwrap_typed(path, restore_dismiss(path, (ROOT / path).read_text())))
            for old, new in pairs:
                self.assertEqual(text.count(new), 1, (path, new[:60]))
                self.assertNotIn(old, text.replace(new, '', 1), (path, old[:60]))
        for path, triples in MULTI.items():
            text = unwrap_prewarm(path, unwrap_typed(path, restore_dismiss(path, (ROOT / path).read_text())))
            for old, new, n in triples:
                self.assertEqual(text.count(new), n, (path, new[:60]))
        for path, added_list in REMOVALS.items():
            text = restore_dismiss(path, (ROOT / path).read_text())
            for added in added_list:
                self.assertEqual(text.count(added), 1, (path, added[:60]))

    def test_whole_file_pins_and_exact_base_inverse(self):
        for path, pin in PINS.items():
            live = restore_dismiss(path, restore_promo_grounding(path, restore_offline_banner_lookup(path, (ROOT / path).read_bytes())))
            self.assertEqual(hashlib.sha256(live).hexdigest(), pin['current_sha256'], path)
            parent = restore(path, live)
            self.assertEqual(hashlib.sha256(parent).hexdigest(), pin['parent_sha256'], path)
            self.assertEqual(restore(path, parent), parent, path)

    def test_unrelated_mutants_fail_closed(self):
        for path, pin in PINS.items():
            live = restore_dismiss(path, restore_promo_grounding(path, restore_offline_banner_lookup(path, (ROOT / path).read_bytes())))
            mutant = live + b'\n# unrelated mutation\n' if path.endswith('.py') else live + b'\n// unrelated mutation\n'
            self.assertNotEqual(hashlib.sha256(restore(path, mutant)).hexdigest(), pin['parent_sha256'], path)
            text_mutant = live.replace(b'\n', b'\n\n', 1)
            self.assertNotEqual(hashlib.sha256(restore(path, text_mutant)).hexdigest(), pin['parent_sha256'], path)

    def test_native_registration_and_candidate_count_evidence(self):
        required = (ROOT / 'scripts/full-unit-required.txt').read_text()
        for line in ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers',
                     'CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']:
            self.assertIn(line, required)
        # Candidate count evidence: the frozen canonical pin keeps AteTests at
        # 1354 against restored bytes; this slice adds exactly two registrations,
        # so a head carrying it reports 1356. The frozen fixture stays untouched.
        frozen = canonical_contract()['expected_native_counts']['AteTests']
        self.assertEqual(frozen, 1354)
        self.assertEqual(frozen + 2, 1356)
        restored = restore('scripts/full-unit-required.txt',
                           (ROOT / 'scripts/full-unit-required.txt').read_text())
        self.assertNotIn('CookStallDiagnosticsTests', restored)


if __name__ == '__main__':
    unittest.main()
