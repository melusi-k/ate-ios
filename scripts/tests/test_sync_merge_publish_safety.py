"""Guard the #498 fail-closed merge-publish decode: counted surfacing, no silent drops."""
import hashlib
from pathlib import Path
import unittest
from sync_merge_publish_safety_delta import contract, restore
ROOT = Path(__file__).resolve().parents[2]
STORE = 'Ate/Store/AppStore.swift'
SYNC = 'Ate/Services/Sync.swift'
SAFETY = 'Ate/Logic/SyncPayloadSafety.swift'

class SyncMergePublishSafetyContracts(unittest.TestCase):
    def test_exact_inverse_and_mutants_fail_closed(self):
        entries = contract()['files']
        for path, entry in entries.items():
            source = (ROOT / path).read_text()
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'], path)
            old = restore(path, source)
            self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), entry['parent_sha256'], path)
            self.assertEqual(restore(path, old), old, path)
            self.assertEqual(restore(path, source.encode()), old.encode(), path)
            for mutant in [source + '// unrelated', source[:-1]]:
                with self.assertRaises(AssertionError): restore(path, mutant)

    def test_no_silent_drop_in_merge_publish(self):
        source = (ROOT / STORE).read_text()
        publish = source.split('func syncNow(reconcileShoppingPush: Bool = true) async {', 1)[1]
        # The publish block must not silently drop encodes or decodes.
        self.assertNotIn('reduce(into: [:]) { $0[$1.id] = try? enc.encode($1) }', publish)
        self.assertNotIn('r.data.values.compactMap { try? dec.decode', publish)
        self.assertNotIn('sh.data.compactMapValues { try? dec.decode', publish)
        self.assertIn('guard skipped == 0 else { throw SyncPayloadSafety.Unmergeable(count: skipped) }', publish)
        # Both domains decode strictly before either is assigned.
        first_decode = publish.index('let mergedRecipes = try SyncMerge.decodeAll(RecipeCard.self, r.data)')
        second_decode = publish.index('let newShop = try SyncMerge.decodeAll(ShoppingItem.self, sh.data)')
        first_assign = publish.index('recipes = mergedRecipes.values.map(RecipeLogic.normalize)')
        self.assertLess(first_decode, second_decode)
        self.assertLess(second_decode, first_assign)
        # The skipped count is surfaced with its own failure message.
        self.assertIn('catch let skipped as SyncPayloadSafety.Unmergeable', publish)
        self.assertIn('syncState = .failed(skipped.errorDescription ?? Self.syncInterruptedMessage)', publish)
        # Receipt validation still runs before any account cleanup or merge.
        self.assertLess(publish.index('try SyncPayloadSafety.validate(remote, owner: s.userID)'),
                        publish.index('SyncMerge.merge'))
        # The local SwiftData cache load path is untouched by this slice.
        self.assertIn('let loaded = rows.compactMap { try? dec.decode(RecipeCard.self, from: $0.json) }', source)

    def test_decode_helper_and_error_shape(self):
        sync = (ROOT / SYNC).read_text()
        helper = sync.split('static func decodeAll<T: Decodable>', 1)[1].split('\n    }\n', 1)[0]
        self.assertIn('guard skipped == 0 else { throw SyncPayloadSafety.Unmergeable(count: skipped) }', helper)
        self.assertIn('try? decoder.decode(T.self, from: raw)', helper)
        # The pure last-write-wins merge is unchanged in shape.
        self.assertIn('Pure last-write-wins merge, unit-testable.', sync)
        safety = (ROOT / SAFETY).read_text()
        self.assertIn('struct Unmergeable: LocalizedError, Equatable', safety)
        self.assertIn('struct Incompatible: LocalizedError, Equatable', safety)
        self.assertIn('incompatible server row(s). Your local data is unchanged.', safety)
        self.assertIn('row(s) could not be safely merged. No further changes were applied.', safety)
        tests = (ROOT / 'AteTests/SyncMergePublishSafetyTests.swift').read_text()
        for name in ['testStrictPublishDecodeCountsAndSurfacesEveryUndecodableRow',
                     'testLegacyAndAdditivePayloadsMergeWithoutTouchingExistingLocalData',
                     'testOneIncompatibleRowPausesWholeReceiptAndKeepsEveryLocalValue',
                     'testUnencodableLocalRowHitsEncodeGuardAndPausesBeforeAnyChange']:
            self.assertIn(name, tests)

if __name__ == '__main__':
    unittest.main()
