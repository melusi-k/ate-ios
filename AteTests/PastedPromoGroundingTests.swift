import XCTest
@testable import Ate

/// #511: pasted promo text is refused, and "What dish is this?" never offers a name the
/// input does not support. Drives the real Add boundary and the real predicates; no mock
/// stands in for the path under test.
@MainActor
final class PastedPromoGroundingTests: XCTestCase {
    /// The F2 fixture from the issue: the delivery advert that invented
    /// "Traditional South African delivery meal" and generated a full recipe from it.
    static let f2Shortened = "191 likes, 6 comments - cookingwith_ritshidze_foods on September 17, 2025: \"Have you tried our food yet? Traditional food for delivery in Midrand and surrounding areas 🤩\""
    static let f2Full = "191 likes, 6 comments - cookingwith_ritshidze_foods on September 17, 2025: \"Have you tried our food yet?\n\nTraditional food for delivery in Midrand and surrounding areas 🤩\n\nText us on WhatsApp 061 588 3516\""
    /// The same advert carrying a cooking verb: the source gate says yes, so only the
    /// advert gate can refuse it. This is the hole #511 leaves open today.
    static let advertWithCookingVerb = "Have you tried our food yet?\nWe cook fresh traditional meals daily for delivery in Midrand.\nOrder on WhatsApp 061 588 3516"
    /// The vague prompt from the issue's second instance: it named no dish, yet the panel
    /// proposed "Umngqusho".
    static let eggsPrompt = "Something quick with eggs"

    /// The model's own invented answer, as the card came back on 12 November.
    static func inventedCard() -> RecipeCard {
        var card = RecipeCard(title: "Traditional South African delivery meal", source: .appleIntelligence)
        card.aiConfidence = 0.3
        card.aiAlternatives = ["Umngqusho (samp and beans)", "Scrambled eggs"]
        return card
    }

    func testAdvertIsRefusedOnThePastedTextPathWithNoCardAndNoModelCall() async {
        // The cooking-verb advert really does pass the source gate, so the refusal below
        // is the advert gate doing the work and not hasSource.
        XCTAssertTrue(SourceDraftImport.hasSource(Self.advertWithCookingVerb))
        XCTAssertFalse(SourceDraftImport.hasSource(Self.f2Full))
        for text in [Self.f2Shortened, Self.f2Full, Self.advertWithCookingVerb] {
            var availabilityChecks = 0, modelCalls = 0
            let backend = OnDeviceBackend(fallback: MockBackend(),
                                          modelAvailable: { availabilityChecks += 1; return true },
                                          modelWillGenerate: { modelCalls += 1 })
            do {
                let result = try await AddPromptSourceImport.parse(.init(mode: .prompt, text: text), using: backend)
                XCTFail("A promo with no dish produced a card titled \(result.card.title)")
            } catch {
                XCTAssertEqual(error.localizedDescription, AddPromptSourceImport.ungroundedPromoMessage)
                XCTAssertTrue(error.localizedDescription.contains("Nothing was generated"))
            }
            XCTAssertEqual(availabilityChecks, 0, "Refused before the model was consulted")
            XCTAssertEqual(modelCalls, 0)
        }
    }

    func testAdvertScreenshotTextIsRefusedWithNoCardAndNoModelCall() async {
        // The other pasted-text path: text read out of a shared or pasted screenshot.
        var modelCalls = 0
        let backend = OnDeviceBackend(fallback: MockBackend(),
                                      modelAvailable: { true },
                                      modelWillGenerate: { modelCalls += 1 },
                                      readImageText: { _ in Self.f2Full })
        do {
            let result = try await AddPromptSourceImport.parse(.init(mode: .image, text: nil, imageDataUrl: "data:image/jpeg;base64,AA=="), using: backend)
            XCTFail("An advert screenshot produced a card titled \(result.card.title)")
        } catch {
            XCTAssertEqual(error.localizedDescription, SourceDraftImport.unreadable.localizedDescription)
        }
        XCTAssertEqual(modelCalls, 0)
    }

    func testDishQuestionOffersOnlyNamesTheInputSupportsAndStaysEmptyOtherwise() {
        // Reach the logic the way the sheet does, through its own mode conversion (#693):
        // asserting the declaration alone is what let a view-enum call site go uncompiled.
        XCTAssertEqual(AddRecipeSheet.importMode(.link), .url)
        XCTAssertEqual(AddRecipeSheet.importMode(.image), .image)
        XCTAssertEqual(AddRecipeSheet.importMode(.prompt), .prompt)
        let card = Self.inventedCard()
        // The question is genuinely asked for this card; the point is what it offers.
        XCTAssertTrue(RecipeQuality.shouldAskDish(card, alreadyConfirmed: false))
        for input in [Self.f2Shortened, Self.f2Full, Self.eggsPrompt] {
            let suggestions = DishQuestionSuggestions.forImport(mode: AddRecipeSheet.importMode(.prompt), input: input, contract: nil, card: card)
            XCTAssertEqual(suggestions, [], "The model's own guess is never offered back as the answer")
            XCTAssertEqual(DishQuestionSuggestions.prefill(suggestions), "", "Nothing identifiable leaves the field empty")
        }
        // Not vacuous: an input that does name dishes still offers them.
        let grounded = DishQuestionSuggestions.forImport(mode: AddRecipeSheet.importMode(.prompt), input: "Mogodu, ujeqe and morogo",
                                                         contract: nil, card: card)
        XCTAssertEqual(grounded, ["Ujeqe (steamed bread)", "Mogodu / ulusu (tripe)", "Morogo"])
        XCTAssertEqual(DishQuestionSuggestions.prefill(grounded), "Ujeqe (steamed bread)")
        // A link's grounding is its verified contract's own dish names.
        let contract = SourceRecipeFidelity.Contract(text: "Bobotie\nIngredients\n500 g mince\nMethod\nBake 40 minutes.",
                                                     ingredients: [], method: "", dishes: ["Bobotie"])
        XCTAssertEqual(DishQuestionSuggestions.forImport(mode: AddRecipeSheet.importMode(.link), input: "https://example.com/bobotie",
                                                         contract: contract, card: card), ["Bobotie"])
        // The photo path keeps its Vision-grounded choices, unchanged.
        var photo = card
        photo.source = .photoGuess
        XCTAssertEqual(DishQuestionSuggestions.forImport(mode: AddRecipeSheet.importMode(.image), input: "", contract: nil, card: photo),
                       RecipeQuality.guesses(photo))
    }

    func testRefusalAndEmptyQuestionReadTheSameGrounding() {
        // One predicate decides both: an input refused as ungrounded can never offer a
        // name, and an input that names a dish is never refused as ungrounded.
        for text in [Self.f2Shortened, Self.f2Full, Self.advertWithCookingVerb] {
            XCTAssertTrue(CaptionAnalysis.isUngroundedPromo(text))
            XCTAssertEqual(CaptionAnalysis.groundedDishes(in: text), [])
        }
        let menu = "88 likes, 3 comments - kasi_kitchen on 1 October 2026: \"Saturday special 🔥 Mogodu, ujeqe and morogo R85. Order on WhatsApp 071 234 5678\""
        XCTAssertFalse(CaptionAnalysis.isUngroundedPromo(menu), "Names a dish")
        XCTAssertFalse(CaptionAnalysis.groundedDishes(in: menu).isEmpty)
        let recipe = "1,204 likes, 40 comments - mzansi.eats on May 1, 2026: \"Chakalaka 🌶 You need 2 onions, 2 peppers, 3 carrots grated, 1 tin baked beans, 2 tsp curry powder. Fry onion 5 minutes, add the rest and simmer 20 minutes.\""
        XCTAssertFalse(CaptionAnalysis.isUngroundedPromo(recipe), "Is a recipe")
    }
}
