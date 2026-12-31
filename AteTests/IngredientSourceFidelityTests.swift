import XCTest
@testable import Ate

/// Source fidelity rules for pasted recipe text (#510).
///
/// Every case here comes from a real failure: the F1 caption that turned two onions into
/// one, gave carrots a clove unit and listed beans twice, plus the engagement counts at the
/// top of the same caption. The last group pins the owner's rule that no unit is invented
/// when the source states none.
final class IngredientSourceFidelityTests: XCTestCase {

    private let f1 = """
    1,204 likes, 40 comments - mzansi.eats on May 1, 2026: "Chakalaka You need 2 onions, 2 peppers, \
    3 carrots grated, 1 tin baked beans, 2 tsp curry powder. Fry onion 5 minutes, add the rest and \
    simmer 20 minutes. Season to taste."
    """

    // MARK: - Parsing a source line

    func testCarriesTheSourceWordingWhenThereIsNoConvertibleUnit() {
        let onions = IngredientSourceFidelity.parse("2 onions")
        XCTAssertEqual(onions?.quantity, 2)
        XCTAssertNil(onions?.convertibleUnit, "the source gives no convertible unit, so none may be produced")
        XCTAssertNil(onions?.carriedUnit)
        XCTAssertEqual(onions?.name, "onions")
        XCTAssertNil(IngredientSourceFidelity.unitForCard(onions!), "2 onions must stay 2 onions")
    }

    func testKeepsAContainerWordAsWritten() {
        let beans = IngredientSourceFidelity.parse("1 tin baked beans")
        XCTAssertEqual(beans?.quantity, 1)
        XCTAssertNil(beans?.convertibleUnit)
        XCTAssertEqual(beans?.carriedUnit, "tin")
        XCTAssertEqual(beans?.name, "baked beans")
    }

    func testNormalisesAUnitThatConvertsCleanly() {
        let curry = IngredientSourceFidelity.parse("2 tsp curry powder")
        XCTAssertEqual(curry?.quantity, 2)
        XCTAssertEqual(curry?.convertibleUnit, "tsp")
        XCTAssertEqual(IngredientSourceFidelity.unitForCard(curry!), "tsp")
    }

    func testReadsFractionsRangesAndGramAmounts() {
        XCTAssertEqual(IngredientSourceFidelity.parse("1/2 cup milk")?.quantity, 0.5)
        XCTAssertEqual(IngredientSourceFidelity.parse("1/2 cup milk")?.convertibleUnit, "cup")
        XCTAssertEqual(IngredientSourceFidelity.parse("2-3 cloves garlic")?.quantity, 2.5)
        XCTAssertEqual(IngredientSourceFidelity.parse("2-3 cloves garlic")?.carriedUnit, "cloves")
        XCTAssertEqual(IngredientSourceFidelity.parse("400 g chopped tomatoes")?.convertibleUnit, "g")
    }

    func testAYearIsNotAQuantity() {
        // "May 1, 2026" is a date label. Reading the year as an amount nags a faithful card.
        XCTAssertNil(IngredientSourceFidelity.parse("2026: Chakalaka"), "a year is not a quantity")
        XCTAssertNil(IngredientSourceFidelity.parse("2026 goals"), "a four-digit year is never an amount")
        XCTAssertEqual(IngredientSourceFidelity.parse("400 g chopped tomatoes")?.quantity, 400,
                       "a real gram amount still parses")
    }

    func testAMethodMentionIsNotASecondListEntry() {
        // The method names the onion. That mention must not join another ingredient's name,
        // or the card's single onion is counted twice and the card is nagged for a duplicate.
        let curry = IngredientSourceFidelity.parse("2 tsp curry powder. Fry onion 5 minutes")
        XCTAssertEqual(curry?.name, "curry powder", "the method sentence must not join the name")
        XCTAssertEqual(curry?.convertibleUnit, "tsp")
        XCTAssertEqual(curry?.quantity, 2)
    }

    func testEngagementCountsAreNotIngredients() {
        XCTAssertNil(IngredientSourceFidelity.parse("1,204 likes"), "a like count must never become a quantity")
        XCTAssertNil(IngredientSourceFidelity.parse("40 comments"))
        XCTAssertNil(IngredientSourceFidelity.parse("no numbers here"))
    }

    // MARK: - Contradictions against the source

    private func card(_ ingredients: [(String, Double, String)]) -> [Ingredient] {
        ingredients.map { Ingredient(name: $0.0, quantity: $0.1, unit: $0.2, notes: nil) }
    }

    func testFlagsACorruptedQuantity() {
        let gaps = IngredientSourceFidelity.gaps(
            source: f1,
            ingredients: card([("onions", 1, ""), ("peppers", 2, ""), ("carrots", 3, ""),
                               ("baked beans", 1, "tin"), ("curry powder", 2, "tsp")])
        )
        XCTAssertTrue(gaps.contains { $0.contains("2 onions") && $0.contains("card says 1") },
                      "the F1 corruption must be reported: \(gaps)")
    }

    func testFlagsAnInventedUnitWhereTheSourceHasNone() {
        let gaps = IngredientSourceFidelity.gaps(
            source: f1,
            ingredients: card([("onions", 2, ""), ("peppers", 2, ""), ("carrots", 3, "cloves"),
                               ("baked beans", 1, "tin"), ("curry powder", 2, "tsp")])
        )
        XCTAssertTrue(gaps.contains { $0.contains("no unit for carrots") },
                      "carrots in cloves is an invented measure: \(gaps)")
    }

    func testFlagsADuplicatedIngredient() {
        let gaps = IngredientSourceFidelity.gaps(
            source: f1,
            ingredients: card([("onions", 2, ""), ("peppers", 2, ""), ("carrots", 3, ""),
                               ("baked beans", 1, "tin"), ("baked beans", 1, "tin"), ("curry powder", 2, "tsp")])
        )
        XCTAssertTrue(gaps.contains { $0.contains("baked beans") && $0.contains("2 times") },
                      "duplicate beans must be reported: \(gaps)")
    }

    func testAFaithfulCardHasNoGaps() {
        let gaps = IngredientSourceFidelity.gaps(
            source: f1,
            ingredients: card([("onions", 2, ""), ("peppers", 2, ""), ("carrots", 3, ""),
                               ("baked beans", 1, "tin"), ("curry powder", 2, "tsp")])
        )
        XCTAssertEqual(gaps, [], "a card that follows the source must not be nagged")
    }

    func testEveryConvertibleAliasMapsToItsCanonicalUnit() {
        for rule in IngredientSourceFidelity.convertibleUnits {
            for alias in rule.aliases {
                let parsed = IngredientSourceFidelity.parse("2 \(alias) salt")
                XCTAssertEqual(parsed?.convertibleUnit, rule.canonical, "alias \(alias) must map to \(rule.canonical)")
            }
        }
    }

    func testAUnitlessLineNeverProducesAConvertibleUnit() {
        XCTAssertNil(IngredientSourceFidelity.parse("2 onions")?.convertibleUnit)
        XCTAssertNil(IngredientSourceFidelity.parse("3 carrots grated")?.convertibleUnit)
    }
}
