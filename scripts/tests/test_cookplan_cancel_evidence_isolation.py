"""Guard the cancel-evidence isolation: a later stall cannot destroy cancel diagnostics."""
from pathlib import Path
import hashlib
import unittest
import yaml
from cookplan_cancel_log_pipeline_delta import restore as restore_log_pipeline
from cookplan_cancel_evidence_isolation_delta import contract, restore
ROOT = Path(__file__).resolve().parents[2]
PATH = '.github/workflows/compile-check.yml'

class CookPlanCancelEvidenceIsolationTests(unittest.TestCase):
    def test_exact_inverse_and_mutants_fail_closed(self):
        entry = contract()['files'][PATH]
        source = restore_log_pipeline(PATH, (ROOT / PATH).read_text())
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])
        old = restore(PATH, source)
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), entry['parent_sha256'])
        self.assertEqual(restore(PATH, old), old)
        self.assertEqual(restore(PATH, source.encode()), old.encode())
        for mutant in [source + '# unrelated', source[:-1]]:
            with self.assertRaises(AssertionError): restore(PATH, mutant)

    def test_cancel_journey_step_owns_its_retention_before_the_nutrition_shard(self):
        source = (ROOT / PATH).read_text()
        order = [source.index('- name: CookPlan saved-plan cancel journey (#660)'),
                 source.index('- name: Retain CookPlan cancel phase ledger'),
                 source.index('- name: Retain selected Nutrition startup liveness'),
                 source.index('- name: Upload nutrition UI diagnostics (early)'),
                 source.index('- name: Nutrition diary and goals UI regressions (#179)')]
        self.assertEqual(order, sorted(order))
        cancel = source[order[0]:order[1]]
        self.assertIn('timeout-minutes: 10', cancel)
        self.assertIn('-only-testing:AteUITests/CookPlanUITests', cancel)
        self.assertIn('--log cookplan-cancel-ui-tests.log', cancel)
        self.assertIn('--output cook-plan-cancel-live-query', cancel)
        self.assertNotIn('NutritionDiaryUITests', cancel)
        # The nutrition shard step body ends at the next step; the later job-end retention
        # steps legitimately keep their own ui_query_samples / lifecycle collectors.
        shard = source[order[4]:source.index('\n      - name:', order[4] + 10)]
        self.assertNotIn('CookPlanUITests', shard)
        self.assertNotIn('ui_query_samples', shard)
        self.assertNotIn('capture-cookplan-process-lifecycle', shard)
        upload = source[order[3]:order[4]]
        for path in ['cookplan-cancel-ui-tests.log', 'cook-plan-cancel-live-query',
                     'cookplan-process-lifecycle', 'cookplan-cancel-ui-tests.xcresult']:
            self.assertIn(path, upload)
        # No test allowance, assertion or selection was weakened anywhere in the move.
        for token in ['-default-test-execution-time-allowance 240', '-maximum-test-execution-time-allowance 480',
                      "-only-testing:AteUITests/NutritionDiaryUITests", 'test-timeouts-enabled YES']:
            self.assertIn(token, source)
        old = restore(PATH, restore_log_pipeline(PATH, source))
        for token in ['-only-testing:', '-skip-testing:', 'exit 1']:
            self.assertGreaterEqual(source.count(token), old.count(token), token)
        self.assertEqual(source.count('CookPlanUITests testSavedRecipePlanWithoutReminderCanBeReopenedAndCancelled'), 1)

    def test_workflow_still_parses_with_unchanged_job_topology(self):
        spec = yaml.safe_load((ROOT / PATH).read_text())
        old = yaml.safe_load(restore(PATH, restore_log_pipeline(PATH, (ROOT / PATH).read_text())))
        self.assertEqual(spec['jobs'].keys(), old['jobs'].keys())
