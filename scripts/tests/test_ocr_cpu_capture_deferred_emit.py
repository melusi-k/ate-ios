"""Guard the deferred OCR cpu-capture emission: no logging inside the measured worker leg."""
import hashlib
from pathlib import Path
import unittest
from ocr_cpu_capture_deferred_emit_delta import contract, restore
ROOT = Path(__file__).resolve().parents[2]
PATH = 'Ate/Services/OnDeviceBackend.swift'

class OCRCpuCaptureDeferredEmitTests(unittest.TestCase):
    def test_exact_inverse_and_mutants_fail_closed(self):
        entry = contract()['files'][PATH]
        source = (ROOT / PATH).read_text()
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])
        old = restore(PATH, source)
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), entry['parent_sha256'])
        self.assertEqual(restore(PATH, old), old)
        self.assertEqual(restore(PATH, source.encode()), old.encode())
        for mutant in [source + '// unrelated', source[:-1]]:
            with self.assertRaises(AssertionError): restore(PATH, mutant)

    def test_mark_never_logs_and_flush_emits_after_finish(self):
        source = (ROOT / PATH).read_text()
        mark = source.split('func mark(_ phase: String) {', 1)[1].split('    }\n', 1)[0]
        self.assertNotIn('logger', mark)
        self.assertNotIn('notice(', mark)
        self.assertIn('rows.append(row)', mark)
        flush = source.split('func flush() {', 1)[1].split('\n    }\n', 1)[0]
        self.assertIn('Self.logger.notice(', flush)
        # The autoclosure captures the class property explicitly (compile break 46278440335).
        self.assertIn('trace=\\(self.trace,', flush)
        self.assertNotIn('trace=\\(trace,', flush)
        self.assertIn('for row in pending', flush)
        self.assertIn('final class OCRCPUPhaseCapture: @unchecked Sendable', source)
        # Emission happens only after the caller is resumed, on both outcomes.
        for outcome in ['finish(.success(lines.joined(separator: "\\n")))', 'finish(.failure(error))']:
            after = source.split(outcome, 1)[1]
            self.assertTrue(after.lstrip().startswith('#if DEBUG\n                        cpuCapture?.flush()\n                        #endif'), outcome)
        # The measured leg contains no cpuCapture Logger call: marks only capture.
        leg = source.split('let req = VNRecognizeTextRequest()', 1)[1].split('try handler.perform([req])', 1)[0]
        self.assertNotIn('logger', leg)

    def test_no_deadline_assertion_or_recognition_weakening(self):
        source = (ROOT / PATH).read_text()
        self.assertIn('static let ocrDeadlineSeconds: TimeInterval = 10', source)
        self.assertIn('req.recognitionLevel = .accurate', source)
        self.assertIn('req.usesLanguageCorrection = true', source)
        tests = (ROOT / 'AteTests/OCRTerminalResultTests.swift').read_text()
        self.assertEqual(tests.count('XCTAssertLessThan(elapsed, OnDeviceBackend.ocrDeadlineSeconds * 0.8'), 2)
        self.assertIn('testRealVisionReadsTallRecipeScreenshotWellInsideDeadline', tests)
        self.assertIn('testMarksCaptureEagerlyAndFlushEmitsInOrderOnce', tests)
        self.assertIn('capture.flush()', tests)
        self.assertNotIn('setUp', tests.split('final class OCRTerminalResultTests', 1)[1].split('testSuccessfulWorkerReturnsText', 1)[0])

if __name__ == '__main__':
    unittest.main()
