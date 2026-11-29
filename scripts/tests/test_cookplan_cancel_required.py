"""Guard the cancel-background required registration, not native qualification."""
from cookplan_cancel_log_pipeline_delta import restore as restore_log_pipeline
from cookplan_cancel_evidence_isolation_delta import restore as restore_evidence_isolation
from pathlib import Path
import hashlib
import re
import unittest
from cookplan_cancel_required_delta import contract, restore
ROOT = Path(__file__).resolve().parents[2]
NAMES = ['CookPlanCancelBackgroundTests/testCancelInBackgroundKeepsLocalCancelImmediateUnderSuspendedRemoval',
         'CookPlanCancelBackgroundTests/testCancelInBackgroundStaysOrderedBeforeLaterReenable',
         'CookPlanCancelBackgroundTests/testCancelInBackgroundReportsRetainedReminder',
         'CookPlanCancelBackgroundTests/testFailedLocalCancelLeavesStateUnchangedAndQueuesNoRemoval']

class CookPlanCancelRequiredTests(unittest.TestCase):
    def test_exact_inverse_and_mutants_fail_closed(self):
        for path, entry in contract()['files'].items():
            source = restore_evidence_isolation(path, restore_log_pipeline(path, (ROOT / path).read_text()))
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])
            old = restore(path, source)
            self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), entry['parent_sha256'])
            self.assertEqual(restore(path, old), old)
            self.assertEqual(restore(path, source.encode()), old.encode())
            for mutant in [source + '// unrelated', source[:-1]]:
                with self.assertRaises(AssertionError): restore(path, mutant)

    def test_four_cancel_background_cases_are_required_and_present(self):
        required = (ROOT / 'scripts/full-unit-required.txt').read_text().splitlines()
        self.assertEqual(required[-4:], NAMES)
        self.assertEqual(len(required), len(set(required)))
        lane = (ROOT / 'scripts/tests/test_unit_lane_routing.py').read_text()
        self.assertIn("cancel_background = [" + ', '.join("'%s'" % n for n in NAMES) + ']', lane)
        self.assertIn('journal_edit + snapshot_walk + cancel_background))', lane)
        native = (ROOT / 'AteTests/CookPlanCancelBackgroundTests.swift').read_text()
        methods = re.findall(r'    func (test\w+)\(', native)
        self.assertEqual(['CookPlanCancelBackgroundTests/' + n for n in methods], NAMES)
