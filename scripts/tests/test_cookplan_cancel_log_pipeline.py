"""Guard the cancel-journey log pipeline: the observed log is really written by the child."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import yaml
from cookplan_cancel_log_pipeline_delta import contract, restore
ROOT = Path(__file__).resolve().parents[2]
PATH = '.github/workflows/compile-check.yml'
PASS_LINE = "Test Case '-[AteUITests.CookPlanUITests testSavedRecipePlanWithoutReminderCanBeReopenedAndCancelled]' passed (1.234 seconds)."
FAIL_LINE = "Test Case '-[AteUITests.CookPlanUITests testSavedRecipePlanWithoutReminderCanBeReopenedAndCancelled]' failed (1.234 seconds)."

def cancel_step_run():
    spec = yaml.safe_load((ROOT / PATH).read_text())
    for job in spec['jobs'].values():
        for step in job.get('steps', []):
            if step.get('name') == 'CookPlan saved-plan cancel journey (#660)':
                return step['run']
    raise AssertionError('cancel journey step missing')

class CookPlanCancelLogPipelineContractTests(unittest.TestCase):
    def test_exact_inverse_and_mutants_fail_closed(self):
        for path, entry in contract()['files'].items():
            source = (ROOT / path).read_text()
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'], path)
            old = restore(path, source)
            self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), entry['parent_sha256'], path)
            self.assertEqual(restore(path, old), old)
            self.assertEqual(restore(path, source.encode()), old.encode())
            for mutant in [source + '# unrelated', source[:-1]]:
                with self.assertRaises(AssertionError): restore(path, mutant)

    def test_step_pipes_child_output_into_the_observed_log_with_native_status(self):
        run = cancel_step_run()
        self.assertIn('set -o pipefail', run)
        self.assertIn('python3 scripts/ui_query_samples.py --log cookplan-cancel-ui-tests.log --simulator "$SIM_ID" --output cook-plan-cancel-live-query -- \\', run)
        self.assertIn('CODE_SIGNING_ALLOWED=NO 2>&1 | python3 -u scripts/stream-ui-test-progress.py --selection cookplan-cancel-ui --log cookplan-cancel-ui-tests.log || status=$?', run)
        # The streamer is the log writer; the sampler only observes the same file.
        streamer = (ROOT / 'scripts/stream-ui-test-progress.py').read_text()
        self.assertIn("open(args.log, 'wb', buffering=0)", streamer)
        wrapper = (ROOT / 'scripts/group28_idle_samples.py').read_text()
        self.assertIn('subprocess.Popen(command)', wrapper)
        self.assertIn('return result if result >= 0 else 128 - result', wrapper)
        # Failure surface and pass evidence still read the log the pipe writes.
        for token in ['grep -q "Executed 0 tests" cookplan-cancel-ui-tests.log',
                      'grep -qF "$evidence" cookplan-cancel-ui-tests.log',
                      'tail -120 cookplan-cancel-ui-tests.log',
                      'timeout-minutes: 10']:
            self.assertIn(token, (ROOT / PATH).read_text() if token == 'timeout-minutes: 10' else run)

    def run_step_with_fake_child(self, exit_code, child_output):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / 'scripts').symlink_to(ROOT / 'scripts')
            shim = tmp / 'bin'
            shim.mkdir()
            (shim / 'xcrun').write_text('#!/bin/bash\nexit 0\n')
            (shim / 'xcodebuild').write_text('#!/bin/bash\ncat "$FAKE_CHILD_OUTPUT"\nexit "$FAKE_CHILD_EXIT"\n')
            os.chmod(shim / 'xcrun', 0o755)
            os.chmod(shim / 'xcodebuild', 0o755)
            child_out = tmp / 'child.out'
            child_out.write_text(child_output)
            env = dict(os.environ, PATH=str(shim) + ':' + os.environ['PATH'],
                       SIM_ID='FAKE-SIM', RUNNER_TEMP=td,
                       FAKE_CHILD_OUTPUT=str(child_out), FAKE_CHILD_EXIT=str(exit_code))
            proc = subprocess.run(['bash', '-c', cancel_step_run()], cwd=td, env=env,
                                  capture_output=True, text=True, timeout=90)
            log = tmp / 'cookplan-cancel-ui-tests.log'
            return proc, log.read_text() if log.exists() else None

    def test_fake_child_pass_writes_the_log_and_emits_the_pass_line(self):
        proc, log = self.run_step_with_fake_child(0,
            "Test Suite 'CookPlanUITests' started\n"
            "Test Case '-[AteUITests.CookPlanUITests testSavedRecipePlanWithoutReminderCanBeReopenedAndCancelled]' started.\n"
            + PASS_LINE + "\n"
            "\t Executed 1 test, with 0 failures (0 unexpected) in 1.234 (1.235) seconds\n")
        self.assertEqual(proc.returncode, 0, 'stdout tail: ' + proc.stdout[-500:] + ' stderr tail: ' + proc.stderr[-500:])
        self.assertIsNotNone(log, 'the pipe must write the observed log file')
        self.assertIn(PASS_LINE, log)
        self.assertIn('UI-PROGRESS selection=cookplan-cancel-ui event=passed', proc.stdout)

    def test_fake_child_failure_preserves_a_nonzero_exit(self):
        proc, log = self.run_step_with_fake_child(42,
            "Test Case '-[AteUITests.CookPlanUITests testSavedRecipePlanWithoutReminderCanBeReopenedAndCancelled]' started.\n"
            + FAIL_LINE + "\n"
            "\t Executed 1 test, with 1 failure (0 unexpected) in 1.234 (1.235) seconds\n")
        self.assertNotEqual(proc.returncode, 0, 'a failing native child must fail the step')
        self.assertIsNotNone(log, 'the failing run still writes its log')
        self.assertIn(FAIL_LINE, log)

if __name__ == '__main__':
    unittest.main()
