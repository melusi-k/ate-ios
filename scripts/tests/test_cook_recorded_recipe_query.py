from pathlib import Path
import unittest
from cook_recorded_recipe_query_delta import restore,OLD,NEW
ROOT=Path(__file__).resolve().parents[2]
PATH='AteUITests/AteUITests.swift'
class CookRecordedRecipeQuery(unittest.TestCase):
    def test_only_recorded_recipe_query_types_and_original_assertions_remain(self):
        source=(ROOT/PATH).read_text()
        section=source.split('func testCookModeCompletionRecordsCookingDay()',1)[1].split('    private func openTodayCookedSheet',1)[0]
        self.assertIn('app.buttons.matching(',section)
        self.assertNotIn('app.descendants(matching: .any).matching(',section)
        for token in ['NSPredicate(format: "identifier BEGINSWITH %@", "tracker.recipe.")',
                      'receipt.step("assert-recorded-recipe", pixels: true) { wait(recordedRecipe, 5) }',
                      'recordedRecipe.label.contains("Miso salmon")',
                      'app.buttons["tracker.day.\\(day)"]',
                      'today.label.contains("cooked") && today.label.contains("today")',
                      'XCTAssertFalse(app.staticTexts["Nothing recorded for this day."].exists']:
            self.assertIn(token,section)
        parent=restore(PATH,source)
        self.assertIn(OLD,parent)
        self.assertNotIn(NEW,parent)
        for mutant in [source.replace(NEW,'',1), source+NEW]:
            with self.assertRaises(AssertionError):restore(PATH,mutant)
