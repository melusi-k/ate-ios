import Foundation

/// The choices "What dish is this?" may offer for an import (#511). A text import
/// proposes only names its own source supports; the model's own guess is never handed
/// back as the answer to the question about it, and when the source names nothing the
/// list, and so the field, stays empty.
///
/// The grounding is `CaptionAnalysis.groundedDishes`, the same glossary half of
/// `CaptionAnalysis.isUngroundedPromo` that refuses an advert with no dish. A refused
/// input never reaches this question, so the refusal and the empty list cannot disagree.
enum DishQuestionSuggestions {
    static let limit = 5

    /// `input` is the text the cook supplied (Prompt). A link's source text is not in
    /// hand at this point, so its verified contract - the dish names the source's own
    /// header carries - is the grounding for that path.
    static func forImport(mode: ParseMode, input: String,
                          contract: SourceRecipeFidelity.Contract?, card: RecipeCard) -> [String] {
        // A photo's choices come from what Vision saw in the image, never from the
        // model's title. That path is unchanged: #511 is about text.
        if mode == .image { return RecipeQuality.guesses(card) }
        var out = CaptionAnalysis.groundedDishes(in: input)
        for dish in contract?.dishes ?? [] where !out.contains(where: { $0.caseInsensitiveCompare(dish) == .orderedSame }) {
            out.append(dish)
        }
        return Array(out.prefix(limit))
    }

    /// What the field is pre-filled with: the first grounded name, or nothing at all.
    static func prefill(_ suggestions: [String]) -> String { suggestions.first ?? "" }
}
