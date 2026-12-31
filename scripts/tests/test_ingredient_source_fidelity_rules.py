#!/usr/bin/env python3
"""Guard the ingredient source-fidelity rules (#510).

Runs under `python3 -m unittest discover -s scripts/tests`, which is the lane that needs no
Xcode. That is the point: it pins the rules the Swift is built against, so a change to the
table or to the no-invention rule fails here even when nobody has a Mac to hand.

What it pins
1. Every convertible unit has a canonical spelling, a kind, and at least one alias.
2. No alias belongs to two rules, and no canonical spelling is claimed twice.
3. Container and shape words are never convertible, so "tin" and "clove" cannot be
   normalised into a measure they are not.
4. The Swift keeps the no-invention rule, its gap message, and the carried wording.
5. The owner's two examples ("2 onions", "1 tin baked beans") stay pinned in the Swift tests.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Ate" / "Logic" / "IngredientSourceFidelity.swift"
TESTS = ROOT / "AteTests" / "IngredientSourceFidelityTests.swift"

RULE_RE = re.compile(
    r'\.init\(canonical:\s*"([^"]+)",\s*kind:\s*\.(\w+),\s*aliases:\s*\[([^\]]*)\]\)'
)


def convertible_rules(text):
    rules = []
    for canonical, kind, aliases in RULE_RE.findall(text):
        parsed = [a.strip().strip('"') for a in aliases.split(",") if a.strip()]
        rules.append((canonical, kind, parsed))
    return rules


def carried_containers(text):
    match = re.search(r"static let carriedContainers: Set<String> = \[(.*?)\]", text, re.S)
    if not match:
        return set()
    return {w.strip().strip('"') for w in match.group(1).split(",") if w.strip()}


class IngredientSourceFidelityRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert SOURCE.exists(), f"missing {SOURCE}"
        assert TESTS.exists(), f"missing {TESTS}"
        cls.source = SOURCE.read_text()
        cls.tests = TESTS.read_text()
        cls.rules = convertible_rules(cls.source)
        cls.containers = carried_containers(cls.source)

    def test_table_is_populated_and_typed(self):
        self.assertGreaterEqual(len(self.rules), 5, "the convertible table lost its rules")
        for canonical, kind, aliases in self.rules:
            with self.subTest(unit=canonical):
                self.assertIn(kind, {"mass", "volume", "count"})
                self.assertTrue(aliases, "a unit with no aliases can never match")

    def test_no_alias_is_claimed_twice(self):
        seen = {}
        for canonical, _kind, aliases in self.rules:
            for alias in aliases:
                with self.subTest(alias=alias):
                    self.assertNotIn(alias, seen, f"{alias} already maps to {seen.get(alias)}")
                seen[alias] = canonical

    def test_no_canonical_spelling_is_claimed_twice(self):
        canonicals = [c for c, _k, _a in self.rules]
        self.assertEqual(len(canonicals), len(set(canonicals)), "a canonical unit is defined twice")

    def test_container_words_are_never_convertible(self):
        aliases = {a for _c, _k, al in self.rules for a in al}
        for word in self.containers:
            with self.subTest(word=word):
                self.assertNotIn(word, aliases, f"{word} is carried, not converted")

    def test_swift_keeps_the_no_invention_rule(self):
        self.assertIn("no unit for", self.source, "the no-invention gap message is gone")
        self.assertIn("carriedUnit", self.source, "the source wording would be lost")

    def test_owner_examples_stay_pinned(self):
        for example in ("2 onions", "1 tin baked beans"):
            with self.subTest(example=example):
                self.assertIn(example, self.tests, f"the tests no longer pin {example!r}")
        self.assertIn("unitForCard", self.tests, "the tests no longer assert what unit a card may carry")


if __name__ == "__main__":
    unittest.main(verbosity=2)
