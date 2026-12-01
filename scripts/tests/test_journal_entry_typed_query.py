from pathlib import Path
import unittest
from journal_entry_typed_query_delta import restore,HELPER_OLD,HELPER_NEW,QUERY_OLD,QUERY_NEW,ANY_OLD,ANY_NEW,PY_REVERTS,unwrap_newer
ROOT=Path(__file__).resolve().parents[2]
PATH='AteUITests/JournalOpenStateUITests.swift'
class JournalEntryTypedQuery(unittest.TestCase):
    def test_entry_queries_are_typed_and_original_assertions_remain(self):
        source=(ROOT/PATH).read_text()
        self.assertEqual(source.count(QUERY_NEW),6)
        self.assertEqual(source.count(ANY_NEW),4)
        self.assertNotIn(QUERY_OLD,source)
        self.assertNotIn(ANY_OLD,source)
        self.assertIn(HELPER_NEW,source)
        # Identifiers not implicated in the allowance breach keep their existing queries.
        self.assertIn('app.descendants(matching: .any).matching(identifier: "journal.detail.text")',source)
        self.assertIn('any("journal.detail.text")',source)
        self.assertEqual(source.count('try uniqueDeleteAlertAction('),8)
        for token in ['XCTAssertFalse(app.buttons["journal.entry"].exists,\n                       "an unavailable journal must not show entries as if all is well")',
                      'let row = app.buttons["journal.entry"]\n        wait(row)\n        XCTAssertTrue(row.label.contains("Generic lentil supper reflection"))',
                      '.matching(NSPredicate(format: "label CONTAINS %@", original)).firstMatch',
                      '.matching(NSPredicate(format: "label CONTAINS %@", committedText)).firstMatch',
                      'XCTAssertFalse(app.buttons["journal.entry"].exists)\n        shot("manual-04-discarded-history")',
                      '"Confirmed deletion must remove the created reflection from history"',
                      'app.buttons["journal.compose.save"].tap()',
                      'wait(app.navigationBars["Journal"])']:
            self.assertIn(token,source)
        parent=restore(PATH,source)
        self.assertEqual(parent.count(QUERY_OLD),6)
        self.assertEqual(parent.count(ANY_OLD),4)
        self.assertNotIn(QUERY_NEW,parent)
        self.assertNotIn(ANY_NEW,parent)
        for mutant in [source.replace(HELPER_NEW,'',1), source.replace(QUERY_NEW,'',1), source+QUERY_NEW, source+ANY_NEW]:
            with self.assertRaises(AssertionError):restore(PATH,mutant)

    def test_era_guard_reverts_restore_exact_pinned_bytes(self):
        import hashlib
        for path, c in PY_REVERTS.items():
            disk = (ROOT / path).read_bytes()
            # Merged live bytes carry the newer eras' wraps; unwrapped they are this era's own form.
            self.assertEqual(hashlib.sha256(unwrap_newer(path, disk.decode()).encode()).hexdigest(), c['new_sha'], path)
            old = restore(path, disk)
            self.assertEqual(hashlib.sha256(old).hexdigest(), c['old_sha'], path)
            self.assertEqual(restore(path, old), old, path)
            self.assertEqual(restore(path, disk.decode()).encode(), old, path)
            for mutant in [disk + b'# unrelated', disk[:-1]]:
                with self.assertRaises(AssertionError): restore(path, mutant)
    def test_unpinned_paths_pass_through_unchanged(self):
        blob = (ROOT / 'project.yml').read_bytes()
        self.assertEqual(restore('project.yml', blob), blob)
        self.assertEqual(restore('scripts/tests/test_unit_lane_routing.py', b'x'), b'x')
