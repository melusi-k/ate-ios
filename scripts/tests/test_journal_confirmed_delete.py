"""Static state and strict UI assertion preservation, not native execution."""
from pathlib import Path
import unittest
from journal_delete_zero_nodes_delta import restore as restore_zero_nodes
from journal_entry_typed_query_delta import restore as restore_typed_entry

ROOT = Path(__file__).resolve().parents[2]
class ConfirmedDeleteTests(unittest.TestCase):
    def test_stable_owner_and_commit_before_dismissal(self):
        s = (ROOT / 'Ate/Views/JournalViews.swift').read_text()
        self.assertIn('.navigationTitle("Journal entry")\n        // The confirmation', s)
        self.assertIn('JournalDeleteConfirmation(isPresented: $confirmDelete, onDelete: deleteConfirmedEntry)', s)
        native = (ROOT / 'Ate/Views/JournalDeleteConfirmation.swift').read_text()
        self.assertIn('delete.accessibilityIdentifier = "journal.delete.confirm"', native)
        d = s.split('private func deleteConfirmedEntry()', 1)[1].split('private func reloadEntry()', 1)[0]
        self.assertLess(d.index('deleteReflection(id: entryID)'), d.index('entry = nil'))
        self.assertLess(d.index('entry = nil'), d.index('store.journalRevision += 1'))
        self.assertLess(d.index('dismiss()'), d.index('store.journalRevision += 1'))
        self.assertIn('deleteProblem =', d)
    def test_original_destructive_assertions_remain(self):
        s = restore_zero_nodes('AteUITests/JournalOpenStateUITests.swift', restore_typed_entry('AteUITests/JournalOpenStateUITests.swift', (ROOT / 'AteUITests/JournalOpenStateUITests.swift').read_text()))
        m = s.split('func testManualReflectionEditSaveCancelAndConfirmedDelete()', 1)[1].split('func testConfirmedDeleteFailure', 1)[0]
        for t in ['Cancel must keep the reflection', 'waitUntilGone(any("journal.detail.text"))', 'wait(app.navigationBars["Journal"])',
                  'Confirmed deletion must remove the created reflection from history']:
            self.assertIn(t, m)
        self.assertIn('confirmButton.tap()', m)
        self.assertIn('timeout: 10', s.split('private func waitUntilGone', 1)[1].split('private func any', 1)[0])
"""Static state and strict UI assertion preservation, not native execution."""
from pathlib import Path
import unittest
from journal_delete_zero_nodes_delta import restore as restore_zero_nodes
from journal_entry_typed_query_delta import restore as restore_typed_entry

ROOT = Path(__file__).resolve().parents[2]
class ConfirmedDeleteTests(unittest.TestCase):
    def test_stable_owner_and_commit_before_dismissal(self):
        s = (ROOT / 'Ate/Views/JournalViews.swift').read_text()
        self.assertIn('.navigationTitle("Journal entry")\n        // The confirmation', s)
        self.assertIn('JournalDeleteConfirmation(isPresented: $confirmDelete, onDelete: deleteConfirmedEntry)', s)
        native = (ROOT / 'Ate/Views/JournalDeleteConfirmation.swift').read_text()
        self.assertIn('delete.accessibilityIdentifier = "journal.delete.confirm"', native)
        d = s.split('private func deleteConfirmedEntry()', 1)[1].split('private func reloadEntry()', 1)[0]
        self.assertLess(d.index('deleteReflection(id: entryID)'), d.index('entry = nil'))
        self.assertLess(d.index('entry = nil'), d.index('store.journalRevision += 1'))
        self.assertLess(d.index('dismiss()'), d.index('store.journalRevision += 1'))
        self.assertIn('deleteProblem =', d)
    def test_original_destructive_assertions_remain(self):
        s = restore_zero_nodes('AteUITests/JournalOpenStateUITests.swift', restore_typed_entry('AteUITests/JournalOpenStateUITests.swift', (ROOT / 'AteUITests/JournalOpenStateUITests.swift').read_text()))
        m = s.split('func testManualReflectionEditSaveCancelAndConfirmedDelete()', 1)[1].split('func testConfirmedDeleteFailure', 1)[0]
        for t in ['Cancel must keep the reflection', 'waitUntilGone(any("journal.detail.text"))', 'wait(app.navigationBars["Journal"])',
                  'Confirmed deletion must remove the created reflection from history']:
            self.assertIn(t, m)
        self.assertIn('confirmButton.tap()', m)
        self.assertIn('timeout: 10', s.split('private func waitUntilGone', 1)[1].split('private func any', 1)[0])
"""Static state and strict UI assertion preservation, not native execution."""
from pathlib import Path
import unittest
from journal_delete_zero_nodes_delta import restore as restore_zero_nodes

ROOT = Path(__file__).resolve().parents[2]
class ConfirmedDeleteTests(unittest.TestCase):
    def test_stable_owner_and_commit_before_dismissal(self):
        s = (ROOT / 'Ate/Views/JournalViews.swift').read_text()
        self.assertIn('.navigationTitle("Journal entry")\n        // The confirmation', s)
        self.assertIn('JournalDeleteConfirmation(isPresented: $confirmDelete, onDelete: deleteConfirmedEntry)', s)
        native = (ROOT / 'Ate/Views/JournalDeleteConfirmation.swift').read_text()
        self.assertIn('delete.accessibilityIdentifier = "journal.delete.confirm"', native)
        d = s.split('private func deleteConfirmedEntry()', 1)[1].split('private func reloadEntry()', 1)[0]
        self.assertLess(d.index('deleteReflection(id: entryID)'), d.index('entry = nil'))
        self.assertLess(d.index('entry = nil'), d.index('store.journalRevision += 1'))
        self.assertLess(d.index('dismiss()'), d.index('store.journalRevision += 1'))
        self.assertIn('deleteProblem =', d)
    def test_original_destructive_assertions_remain(self):
        s = restore_zero_nodes('AteUITests/JournalOpenStateUITests.swift', (ROOT / 'AteUITests/JournalOpenStateUITests.swift').read_text())
        m = s.split('func testManualReflectionEditSaveCancelAndConfirmedDelete()', 1)[1].split('func testConfirmedDeleteFailure', 1)[0]
        for t in ['Cancel must keep the reflection', 'waitUntilGone(any("journal.detail.text"))', 'wait(app.navigationBars["Journal"])',
                  'Confirmed deletion must remove the created reflection from history']:
            self.assertIn(t, m)
        self.assertIn('confirmButton.tap()', m)
        self.assertIn('timeout: 10', s.split('private func waitUntilGone', 1)[1].split('private func any', 1)[0])
