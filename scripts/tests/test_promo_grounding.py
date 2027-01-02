"""#511 promo grounding: source/inverse guards. Not native device or Swift proof."""
from pathlib import Path
import hashlib, json, unittest
from promo_grounding_delta import restore
from keyboard_probe_delta import restore as restore_keyboard_probe
from sync_permission_delta import restore as restore_sync_permission

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / 'scripts/tests/promo_grounding_inverse.json'
FIXTURE_SHA = '2d5f2713df6bceb82a92c2c69394e0b5ace1dcf2a8ea5bc9b9ce15c32109b733'

NATIVE = [
    'PastedPromoGroundingTests/testAdvertIsRefusedOnThePastedTextPathWithNoCardAndNoModelCall',
    'PastedPromoGroundingTests/testAdvertScreenshotTextIsRefusedWithNoCardAndNoModelCall',
    'PastedPromoGroundingTests/testDishQuestionOffersOnlyNamesTheInputSupportsAndStaysEmptyOtherwise',
    'PastedPromoGroundingTests/testRefusalAndEmptyQuestionReadTheSameGrounding',
]


class PromoGroundingGuard(unittest.TestCase):
    def contract(self):
        raw = PAYLOAD.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE_SHA, 'promo grounding inverse changed')
        return json.loads(raw)

    def test_exact_inverse_reconstructs_every_parent(self):
        for path, entry in self.contract().items():
            live = restore_sync_permission(path, restore_keyboard_probe(path, (ROOT / path).read_text()))
            self.assertEqual(hashlib.sha256(live.encode()).hexdigest(), entry['current_sha'], path)
            # Each recorded fragment is still the only difference from the parent.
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

    def test_gate_runs_the_shared_predicate_before_the_source_gate(self):
        view = (ROOT / 'Ate/Views/AddRecipeSheet.swift').read_text()
        gate = view.split('static func parse(_ request: ParseRequest', 1)[1].split('let result: (card: RecipeCard', 1)[0]
        self.assertIn('guard !CaptionAnalysis.isUngroundedPromo(text) else { throw BackendError(message: ungroundedPromoMessage) }', gate)
        advert_gate = 'guard !CaptionAnalysis.isUngroundedPromo(text) else { throw BackendError(message: ungroundedPromoMessage) }'
        source_gate = 'guard SourceDraftImport.hasSource(text) else { throw BackendError(message: missingSourceMessage) }'
        self.assertIn(advert_gate, gate)
        self.assertIn(source_gate, gate)
        self.assertLess(gate.index(advert_gate), gate.index(source_gate),
                        'The advert gate runs before the source gate, so a cooking verb cannot admit an advert')
        self.assertIn('static let ungroundedPromoMessage =', view)
        self.assertIn('Nothing was generated.', view.split('static let ungroundedPromoMessage =', 1)[1].split('\n', 1)[0])

    def test_dish_question_proposes_only_grounded_names(self):
        view = (ROOT / 'Ate/Views/AddRecipeSheet.swift').read_text()
        panel = view.split('let sourceBound', 1)[1].split('pendingDishContract = boundContract', 1)[0]
        self.assertIn('DishQuestionSuggestions.forImport(mode: Self.importMode(mode)', panel,
                      'The view enum is converted at the call site, never passed to the logic layer')
        self.assertIn('static func importMode(_ mode: Mode) -> ParseMode {', view)
        self.assertIn('dishAnswer = DishQuestionSuggestions.prefill(g)', panel)
        self.assertNotIn('RecipeQuality.guesses', panel, 'A text import never re-proposes the model title')
        suggestions = (ROOT / 'Ate/Logic/DishQuestionSuggestions.swift').read_text()
        self.assertIn('var out = CaptionAnalysis.groundedDishes(in: input)', suggestions)
        self.assertIn('if mode == .image { return RecipeQuality.guesses(card) }', suggestions)
        self.assertIn('static func prefill(_ suggestions: [String]) -> String { suggestions.first ?? "" }', suggestions)

    def test_grounding_has_one_definition(self):
        prompt = (ROOT / 'Ate/Logic/RecipePrompt.swift').read_text()
        self.assertEqual(prompt.count('static func isUngroundedPromo('), 1)
        self.assertEqual(prompt.count('static func groundedDishes('), 1)
        self.assertIn('return isPromo(c) && !hasRecipeSignals(c) && groundedDishes(in: c).isEmpty', prompt)
        self.assertIn('CuisineGlossary.matches(in: stripInstagramPrefix(raw)).map(\\.name)', prompt)
        fidelity = (ROOT / 'Ate/Logic/SourceRecipeFidelity.swift').read_text()
        self.assertIn('if CaptionAnalysis.isUngroundedPromo(raw) {', fidelity,
                      'The refusal predicate stays the single source of "an advert with nothing to ground on"')

    def test_native_fixture_exists_and_is_required_in_the_full_unit_suite(self):
        native = (ROOT / 'AteTests/PastedPromoGroundingTests.swift').read_text()
        for token in ['cookingwith_ritshidze_foods', 'Traditional food for delivery in Midrand',
                      'Something quick with eggs', 'We cook fresh traditional meals daily for delivery in Midrand',
                      'AddPromptSourceImport.ungroundedPromoMessage',
                      'XCTAssertTrue(SourceDraftImport.hasSource(Self.advertWithCookingVerb))',
                      'XCTAssertEqual(availabilityChecks, 0,', 'XCTAssertEqual(modelCalls, 0)',
                      'AddRecipeSheet.importMode(.link)', 'AddRecipeSheet.importMode(.prompt)',
                      'DishQuestionSuggestions.prefill(suggestions)',
                      'RecipeQuality.shouldAskDish(card, alreadyConfirmed: false)']:
            self.assertIn(token, native)
        required = (ROOT / 'scripts/full-unit-required.txt').read_text().splitlines()
        for name in NATIVE:
            self.assertIn(name, required)


if __name__ == '__main__':
    unittest.main()
