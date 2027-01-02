"""#699 offline banner lookup: source/inverse guards. Not native device or Swift proof."""
from pathlib import Path
import hashlib, json, unittest
from offline_banner_lookup_delta import restore

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / 'scripts/tests/offline_banner_lookup_inverse.json'
FIXTURE_SHA = '491d4d600914e40b7716635b1a5da6a226539fa960aac2004cdfe3aaa0568be6'


class OfflineBannerLookupGuard(unittest.TestCase):
    def contract(self):
        raw = PAYLOAD.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE_SHA, 'offline banner lookup inverse changed')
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

    def test_both_call_sites_scope_to_the_concrete_type(self):
        tests = (ROOT / 'AteUITests/AteUITests.swift').read_text()
        coverage = (ROOT / 'AteUITests/CoverageUITests.swift').read_text()
        self.assertIn('wait(app.staticTexts["offlineBanner"].firstMatch, 8)', tests)
        self.assertIn('let banner = app.staticTexts["offlineBanner"].firstMatch', coverage)
        # Nothing anywhere still walks every element type for this identifier.
        for path in ('AteUITests/AteUITests.swift', 'AteUITests/CoverageUITests.swift'):
            self.assertNotIn('descendants(matching: .any)["offlineBanner"]', (ROOT / path).read_text(), path)

    def test_the_scope_change_is_the_only_change(self):
        # The era's own contract: exactly two files, one fragment each, both the banner lookup.
        contract = self.contract()
        touched = [p for p in contract if p.startswith('AteUITests/')]
        self.assertEqual(sorted(touched), ['AteUITests/AteUITests.swift', 'AteUITests/CoverageUITests.swift'])
        for path in touched:
            self.assertEqual(len(contract[path]['fragments']), 1, path)
            self.assertIn('offlineBanner', contract[path]['fragments'][0]['new'], path)
        # No timeout, retry or other .any site moves with it.
        for path in touched:
            new = contract[path]['fragments'][0]['new']
            self.assertNotIn('timeout', new.lower())
            self.assertNotIn('retry', new.lower())
        self.assertNotIn('CookIngredientsUITests', ' '.join(contract))

    def test_the_element_is_a_single_labelled_banner(self):
        view = (ROOT / 'Ate/Views/Components.swift').read_text()
        banner = view.split('struct OfflineBanner: View {', 1)[1].split('\n}', 1)[0]
        self.assertIn('Label(L10n.offlineBanner, systemImage: "wifi.slash")', banner)
        self.assertIn('.accessibilityIdentifier("offlineBanner")', banner)
        self.assertNotIn('accessibilityElement(children:', banner,
                         'a container wrapper would make the identifier an other-element, not a StaticText')


if __name__ == '__main__':
    unittest.main()
