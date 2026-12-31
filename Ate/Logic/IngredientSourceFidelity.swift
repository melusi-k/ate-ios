import Foundation

/// Source fidelity for pasted recipe text (#510).
///
/// The model reads a caption like "2 onions, 3 carrots grated, 1 tin baked beans" and
/// sometimes returns a card that contradicts it: two onions become one, carrots acquire
/// a clove unit, beans appear twice. This file holds the deterministic rules that catch
/// that, and the rules are data so they can be changed without touching the logic.
///
/// The rule that matters most, and the reason this is not a converter: when the source
/// gives no convertible unit, the card carries the source wording unchanged. "2 onions"
/// stays "2 onions". Nothing is invented to look tidy, because an invented unit claims
/// precision the source never had.
enum IngredientSourceFidelity {

    /// A unit we are willing to canonicalise, with every spelling seen in real sources.
    /// `kind` exists so a mass can never be silently swapped for a count.
    struct UnitRule: Equatable {
        enum Kind: String { case mass, volume, count }
        let canonical: String
        let kind: Kind
        let aliases: [String]
    }

    /// Only units that convert cleanly between spellings of the same measure. Anything
    /// else (tin, bunch, pinch, clove, slice, handful) is deliberately absent: those are
    /// carried through as written, never converted.
    static let convertibleUnits: [UnitRule] = [
        .init(canonical: "g", kind: .mass, aliases: ["g", "gr", "gram", "grams"]),
        .init(canonical: "kg", kind: .mass, aliases: ["kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"]),
        .init(canonical: "oz", kind: .mass, aliases: ["oz", "ounce", "ounces"]),
        .init(canonical: "lb", kind: .mass, aliases: ["lb", "lbs", "pound", "pounds"]),
        .init(canonical: "ml", kind: .volume, aliases: ["ml", "mls", "millilitre", "millilitres", "milliliter", "milliliters"]),
        .init(canonical: "l", kind: .volume, aliases: ["l", "litre", "litres", "liter", "liters"]),
        .init(canonical: "cup", kind: .volume, aliases: ["cup", "cups"]),
        .init(canonical: "tbsp", kind: .volume, aliases: ["tbsp", "tbsps", "tablespoon", "tablespoons"]),
        .init(canonical: "tsp", kind: .volume, aliases: ["tsp", "tsps", "teaspoon", "teaspoons"]),
    ]

    /// Words that look like a measure but are a container or a shape. Carried, not converted.
    static let carriedContainers: Set<String> = [
        "tin", "tins", "can", "cans", "jar", "jars", "bunch", "bunches", "pinch", "pinches",
        "clove", "cloves", "slice", "slices", "handful", "handfuls", "packet", "packets", "sachet", "sachets",
    ]

    /// One ingredient as the source states it.
    struct SourceIngredient: Equatable {
        let quantity: Double
        /// Nil when the source gave no convertible unit. Never filled in by guessing.
        let convertibleUnit: String?
        /// The source's own measure wording when it is a container or shape ("tin", "cloves").
        let carriedUnit: String?
        let name: String
    }

    /// Lines at the top of a social caption that are engagement counts, not ingredients.
    /// "1,204 likes" must never become 1204 of anything.
    static let engagementMarkers: Set<String> = ["likes", "like", "comments", "comment", "shares", "share", "views", "followers"]

    /// A four-digit number in this range is a year, not an amount. "May 1, 2026" is a date
    /// label, so a caption dated 2026 must never be nagged for using 2026 of anything.
    /// Data, like the other rules: the range can be read and changed here.
    static let yearRange: ClosedRange<Int> = 1900...2099

    /// What makes a number part of a date rather than an amount: "2026-05-01" is a label,
    /// not 2026 of anything.
    static let dateSeparators: Set<Character> = ["-", "/", "."]

    /// An ingredient's name ends at the first sentence break. Without this, a line like
    /// "2 tsp curry powder. Fry onion 5 minutes" carries the method into the name, and the
    /// onion named in the method is then counted as a second list entry. An ingredient
    /// named in the method is not an ingredient added to the list.
    static let nameTerminators: Set<Character> = [".", "!", ";"]

    /// Parse one source line, or nil when the line states no quantity at all.
    ///
    /// Deliberately narrow: it reads a leading number, then at most one measure word, then
    /// the rest as the name. It does not try to understand sentences.
    static func parse(_ line: String) -> SourceIngredient? {
        let cleaned = line
            .replacingOccurrences(of: "\u{2013}", with: "-")
            .replacingOccurrences(of: "\u{2014}", with: "-")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else { return nil }

        // Leading quantity: "2", "1.5", "1/2", "2-3".
        var scalars = Substring(cleaned)
        var numberText = ""
        while let ch = scalars.first, ch.isNumber || ch == "." || ch == "/" || ch == "," || ch == "-" {
            numberText.append(ch)
            scalars = scalars.dropFirst()
        }
        guard let quantity = decimal(numberText) else { return nil }
        // A year is a date label, not a quantity (yearRange). A whole date is a label only,
        // but a caption like "May 1, 2026: You need 2 onions" still lists its ingredients
        // after the date, so parsing continues at the next number rather than dropping them.
        if let whole = Int(numberText), yearRange.contains(whole) {
            if let next = scalars.first, dateSeparators.contains(next),
               scalars.dropFirst().first?.isNumber == true { return nil }
            guard let digit = scalars.firstIndex(where: { $0.isNumber }) else { return nil }
            return parse(String(scalars[digit...]))
        }

        let remainder = scalars.trimmingCharacters(in: .whitespaces)
        guard !remainder.isEmpty else { return nil }
        let words = remainder.split(separator: " ").map(String.init)
        guard let firstWord = words.first else { return nil }
        let firstLower = firstWord.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ",.;:"))

        // Engagement counts are not ingredients.
        if engagementMarkers.contains(firstLower) { return nil }

        if let rule = convertibleUnits.first(where: { $0.aliases.contains(firstLower) }) {
            guard let name = ingredientName(words.dropFirst()) else { return nil }
            return .init(quantity: quantity, convertibleUnit: rule.canonical, carriedUnit: nil, name: name)
        }
        if carriedContainers.contains(firstLower) {
            guard let name = ingredientName(words.dropFirst()) else { return nil }
            return .init(quantity: quantity, convertibleUnit: nil, carriedUnit: firstLower, name: name)
        }
        // No unit at all: the wording after the number is the name, and no unit is invented.
        guard let name = ingredientName(words[...]) else { return nil }
        return .init(quantity: quantity, convertibleUnit: nil, carriedUnit: nil, name: name)
    }

    /// The canonical unit a card should carry for a parsed source ingredient, or nil when
    /// the source gave nothing convertible. Nil means "do not invent one".
    static func unitForCard(_ source: SourceIngredient) -> String? { source.convertibleUnit }

    /// Gaps where a card contradicts its own pasted source. Empty means the card agrees.
    ///
    /// Only contradictions are reported: a stated quantity that differs, or a convertible
    /// unit of a different kind. A card that adds a detail the source omitted is not a gap.
    static func gaps(source: String, ingredients: [Ingredient]) -> [String] {
        let parsed = source
            .components(separatedBy: CharacterSet(charactersIn: ",\n"))
            .compactMap { parse($0) }
        guard !parsed.isEmpty else { return [] }

        var gaps: [String] = []
        for expected in parsed {
            let matches = ingredients.filter { sameIngredient($0.name, expected.name) }
            if matches.isEmpty {
                gaps.append("The source lists \(trim(expected.quantity)) \(expected.carriedUnit.map { $0 + " " } ?? "")\(expected.name); the card has no ingredient for it.")
                continue
            }
            if matches.count > 1 {
                gaps.append("The source lists \(expected.name) once; the card lists it \(matches.count) times.")
            }
            let card = matches[0]
            if card.quantity != expected.quantity {
                gaps.append("The source says \(trim(expected.quantity)) \(expected.name); the card says \(trim(card.quantity)). Use the source quantity.")
            }
            if let sourceUnit = expected.convertibleUnit,
               let cardRule = convertibleUnits.first(where: { $0.aliases.contains(card.unit.lowercased()) || $0.canonical == card.unit.lowercased() }),
               let sourceRule = convertibleUnits.first(where: { $0.canonical == sourceUnit }),
               cardRule.kind != sourceRule.kind {
                gaps.append("The source measures \(expected.name) in \(sourceRule.canonical); the card uses \(cardRule.canonical), which is a different kind of measure.")
            }
            // The rule the owner set: no unit in the source means no unit invented.
            if expected.convertibleUnit == nil, expected.carriedUnit == nil, !card.unit.isEmpty {
                let cardUnit = card.unit.lowercased()
                let invented = convertibleUnits.contains { $0.canonical == cardUnit || $0.aliases.contains(cardUnit) }
                    || carriedContainers.contains(cardUnit)
                if invented {
                    gaps.append("The source gives no unit for \(expected.name); the card adds \(card.unit). Carry the source wording instead.")
                }
            }
        }
        return gaps
    }

    /// The ingredient's own name, cut at the first sentence break (nameTerminators).
    private static func ingredientName(_ words: ArraySlice<String>) -> String? {
        let joined = words.joined(separator: " ")
        let end = joined.firstIndex(where: { nameTerminators.contains($0) }) ?? joined.endIndex
        let name = String(joined[..<end]).trimmingCharacters(in: CharacterSet(charactersIn: " ,.;:"))
        return name.isEmpty ? nil : name
    }

    private static func sameIngredient(_ cardName: String, _ sourceName: String) -> Bool {
        func words(_ s: String) -> Set<String> {
            Set(s.lowercased()
                .split(whereSeparator: { !$0.isLetter })
                .map(String.init)
                .filter { $0.count > 2 && !["the", "and", "for", "with", "grated", "chopped", "finely", "sliced", "diced", "fresh", "large", "small", "medium", "optional"].contains($0) })
        }
        let a = words(cardName), b = words(sourceName)
        guard !a.isEmpty, !b.isEmpty else { return false }
        // Singular/plural: compare stems so "onions" matches "onion".
        func stem(_ s: String) -> String { s.count > 3 && s.hasSuffix("s") ? String(s.dropLast()) : s }
        return !a.map(stem).filter(b.map(stem).contains).isEmpty
    }

    private static func trim(_ value: Double) -> String {
        value == value.rounded() ? String(Int(value)) : String(value)
    }

    /// "1,204" and "1/2" and "2-3" and "1.5" all become a single number.
    private static func decimal(_ text: String) -> Double? {
        let t = text.replacingOccurrences(of: ",", with: "")
        if t.contains("/") {
            let parts = t.split(separator: "/")
            if parts.count == 2, let n = Double(parts[0]), let d = Double(parts[1]), d != 0 { return n / d }
            return nil
        }
        if t.contains("-") {
            let parts = t.split(separator: "-")
            if parts.count == 2, let a = Double(parts[0]), let b = Double(parts[1]) { return (a + b) / 2 }
            return nil
        }
        return Double(t)
    }
}
