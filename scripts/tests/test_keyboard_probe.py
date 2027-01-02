"""#702 keyboard probe: source/inverse guards. Not native device or Swift proof.

The nutrition scroll helpers used to read `app.keyboards.firstMatch` for the keyboard's top edge
on every pass of the re-measure loop. That query is an app-wide accessibility snapshot, and one
AX stall at it cost three 31s timeouts inside the loop (CI log: 50.05s -> 50.92s, then 123.82s in
0.24s of test code). The helpers now read the keyboard's own end frame from an indexed DEBUG-only
probe element instead. These guards pin that shape; only an executed lane can prove the timing.
"""
from pathlib import Path
import hashlib, json, unittest
from keyboard_probe_delta import restore

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / 'scripts/tests/keyboard_probe_inverse.json'
FIXTURE_SHA = 'c8b2364414c05cbd9f2da07988e8bae47fa2f06fd423fba85ce7f2cc32ff8767'

DIARY = 'AteUITests/NutritionDiaryUITests.swift'
GOALS = 'AteUITests/NutritionGoalsUITests.swift'
APP = 'Ate/App/AteApp.swift'
IDENTIFIER = 'qa.keyboardTop'
FLAG = '-qaKeyboardTop'


class KeyboardProbeGuard(unittest.TestCase):
    def contract(self):
        raw = PAYLOAD.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE_SHA, 'keyboard probe inverse changed')
        return json.loads(raw)

    def test_exact_inverse_reconstructs_every_parent(self):
        for path, entry in self.contract().items():
            live = (ROOT / path).read_text()
            self.assertEqual(hashlib.sha256(live.encode()).hexdigest(), entry['current_sha'], path)
            for fragment in entry['fragments']:
                self.assertEqual(live.count(fragment['new']), fragment.get('count', 1), path)
                self.assertTrue(fragment['new'], path)
            parent = restore(path, live)
            self.assertNotEqual(parent, live, path)
            self.assertEqual(hashlib.sha256(parent.encode()).hexdigest(), entry['parent_sha'], path)
            self.assertEqual(restore(path, parent), parent, path)
            # Tolerant by design: content that is not this era's is left to the older era,
            # which is what keeps every older era's own pin authoritative.
            unrelated = live + '\n// unrelated\n'
            self.assertEqual(restore(path, unrelated), unrelated, path)

    def test_scroll_helpers_read_the_probe_not_an_app_wide_keyboard_query(self):
        for path in (DIARY, GOALS):
            source = (ROOT / path).read_text()
            # The band bound is computed from the number the probe publishes.
            self.assertIn('private func bottomClearBound(_ app: XCUIApplication, keyboardTop: CGFloat?', source, path)
            self.assertIn('if let keyboardTop { bound = min(bound, keyboardTop - 8) }', source, path)
            self.assertNotIn('keyboard.frame', source, path)
            self.assertNotIn('keyboard: keyboardUp ? keyboard : nil', source, path)
            # One helper, one element read, in both files.
            self.assertEqual(source.count('private enum KeyboardInset {'), 1, path)
            self.assertEqual(source.count('static func top(in app: XCUIApplication) -> CGFloat?'), 1, path)
            self.assertIn('let probe = app.staticTexts["%s"]' % IDENTIFIER, source, path)
            self.assertIn('guard probe.exists, let value = Double(probe.label), value > 0 else { return nil }', source, path)
            # The loop measures the keyboard through that helper, and both recovery branches
            # key off it, so nothing in the loop queries the keyboard collection.
            self.assertIn('let keyboardTop = KeyboardInset.top(in: app)', source, path)
            self.assertNotIn('keyboardUp', source, path)
            self.assertEqual(source.count('keyboardTop != nil &&'), {'AteUITests/NutritionDiaryUITests.swift': 2}.get(path, 1), path)
            self.assertIn('bottomClearBound(app, keyboardTop: KeyboardInset.top(in: app)', source, path)
            # Every launch in these files asks for the probe, so no run silently reads nil.
            launches = [line for line in source.splitlines() if 'launchArguments = [' in line]
            self.assertTrue(launches, path)
            for line in launches:
                self.assertIn(FLAG, line, path)
        # No other UI test reads the probe.
        readers = [p for p in (ROOT / 'AteUITests').rglob('*.swift') if IDENTIFIER in p.read_text()]
        self.assertEqual(sorted(str(p.relative_to(ROOT)) for p in readers), [DIARY, GOALS])

    def test_probe_is_debug_only_and_reports_the_keyboards_own_end_frame(self):
        app = (ROOT / APP).read_text()
        # Declared inside a DEBUG region, and that region closes before the next diagnostic.
        marker = '/// UI-test-only keyboard geometry (#702)'
        self.assertEqual(app.count(marker), 1)
        block = app.split(marker, 1)[1].split('#if DEBUG\n/// Notification timing only', 1)[0]
        self.assertEqual(block.count('#if DEBUG'), 0, 'the probe sits inside a DEBUG region, not beside one')
        self.assertEqual(block.count('#endif'), 1, 'the probe DEBUG region closes once')
        self.assertIn('@MainActor enum KeyboardTopProbe {', block)
        self.assertIn('static let identifier = "%s"' % IDENTIFIER, block)
        self.assertIn('static func startIfRequested()', block)
        self.assertIn('guard isEnabled, tokens.isEmpty else { return }', block)
        # The four notifications the existing focus diagnostic observes, and the system's own
        # end frame - the same payload the AX keyboard element carries.
        for name in ('UIResponder.keyboardWillShowNotification', 'UIResponder.keyboardDidShowNotification',
                     'UIResponder.keyboardWillHideNotification', 'UIResponder.keyboardDidHideNotification'):
            self.assertEqual(block.count(name), 1, name)
        self.assertIn('note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey]', block)
        self.assertIn('top = hidden ? 0 : max(0, frame.minY)', block)
        # Started with the other DEBUG diagnostics, inside the same DEBUG region.
        self.assertIn('        KeyboardTopProbe.startIfRequested()\n        #endif', app)

    def test_probe_does_not_exist_when_the_flag_is_absent(self):
        app = (ROOT / APP).read_text()
        enabled = app.split('static var isEnabled: Bool {', 1)[1].split('\n    }', 1)[0]
        self.assertIn('AppConfig.isUITesting', enabled)
        self.assertIn('ProcessInfo.processInfo.arguments.contains("%s")' % FLAG, enabled)
        self.assertIn('&&', enabled, 'both the UI-testing gate and the launch flag are required')
        # The element is rendered only when that gate is true, so a run without the flag has no
        # probe to read and the helpers see nil (no keyboard) exactly as before.
        element = 'Text("\\(Int(KeyboardTopProbe.top))")'
        self.assertEqual(app.count(element), 1)
        before = app.split(element, 1)[0]
        opened = before.rfind('#if DEBUG')
        self.assertGreater(opened, before.rfind('#endif'), 'the probe element is inside a DEBUG region')
        guarded = before[opened:]
        self.assertIn('if KeyboardTopProbe.isEnabled {', guarded)
        self.assertIn('.accessibilityIdentifier(KeyboardTopProbe.identifier)', app.split(element, 1)[1].split('}', 1)[0])
        self.assertIn('.allowsHitTesting(false)', app.split(element, 1)[1].split('}', 1)[0])
        # And nothing else in the app declares it.
        self.assertEqual(app.count('enum KeyboardTopProbe'), 1)


if __name__ == '__main__':
    unittest.main()
