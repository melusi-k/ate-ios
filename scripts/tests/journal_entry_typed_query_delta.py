"""Exact Journal entry row query typing correction (240s allowance breach at :487)."""
HELPER_OLD='''    private func any(_ identifier: String) -> XCUIElement {'''
HELPER_NEW='''    /// Journal entry rows are NavigationLinks (JournalViews), exposed as Buttons, so entry
    /// lookups use typed app.buttons queries: an Any-typed descendants scan cost ~31s per
    /// evaluation (run 46176513162, job 141076371485 step 8, retries t=103.41/134.52/165.69s)
    /// and pushed testManualSaveFailureVisibleInCompactLandscape past the 240s allowance.
    private func any(_ identifier: String) -> XCUIElement {'''
QUERY_OLD='app.descendants(matching: .any).matching(identifier: "journal.entry")'
QUERY_NEW='app.buttons.matching(identifier: "journal.entry")'
ANY_OLD='any("journal.entry")'
ANY_NEW='app.buttons["journal.entry"]'
# Era-guard reverts: this delta's own edits to older guard test files, undone exactly
# so the older contracts still see the bytes they pinned. (new_sha -> old_sha)
PY_REVERTS={
 'scripts/tests/test_journal_confirmed_delete.py':{
  'new_sha':'f2050e77a1319f6bb88100bec83fd5ae44c41871f518cb981405473618be2a88',
  'old_sha':'104619b921d0ca647daf337c628ff05fd58fe633e5647fe6266867c9ac95bafa',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ("        s = restore_zero_nodes('AteUITests/JournalOpenStateUITests.swift', restore_typed_entry('AteUITests/JournalOpenStateUITests.swift', (ROOT / 'AteUITests/JournalOpenStateUITests.swift').read_text()))\n","        s = restore_zero_nodes('AteUITests/JournalOpenStateUITests.swift', (ROOT / 'AteUITests/JournalOpenStateUITests.swift').read_text())\n"),
  ]},
 'scripts/tests/test_journal_delete_current_query.py':{
  'new_sha':'68df46d7d009a500f856671024fb9843fd30d6c6e62bcaf529c7550032b778e8',
  'old_sha':'6095520324e09de9c62731d4dd6facc48b90f836e0e1d75c439cef14a7922538',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ("        source = restore_zero_nodes(c['path'], restore_typed_entry(c['path'], (ROOT / c['path']).read_text()))\n","        source = restore_zero_nodes(c['path'], (ROOT / c['path']).read_text())\n"),
   ("        source = restore_zero_nodes(c['path'], restore_typed_entry(c['path'], (ROOT / c['path']).read_text()))\n","        source = restore_zero_nodes(c['path'], (ROOT / c['path']).read_text())\n"),
  ]},
 'scripts/tests/test_journal_delete_snapshot.py':{
  'new_sha':'cd0877b79498ac40a6fe8561861f8193f89544334e1bdc1a57fc01e39f1fa6c4',
  'old_sha':'0bddbaa412f483994993718f0ab2cf606de4b84a66b17e78eef07f0529980196',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ('            source = restore_typed_entry(path, (ROOT / path).read_text())\n','            source = (ROOT / path).read_text()\n'),
   ('            self.assertEqual(hashlib.sha256(restore_goals(path, restore_typed_entry(path, (ROOT / path).read_bytes()))).hexdigest(), digest, path)\n','            self.assertEqual(hashlib.sha256(restore_goals(path, (ROOT / path).read_bytes())).hexdigest(), digest, path)\n'),
   ('        current = restore_typed_entry(path, (ROOT / path).read_text()); old = restore(path, current)\n','        current = (ROOT / path).read_text(); old = restore(path, current)\n'),
  ]},
 'scripts/tests/test_journal_delete_zero_nodes.py':{
  'new_sha':'0860bcc622b99566db8d36dee266620c6b14f5732f3054c2da1deaf6b3b0f0d3',
  'old_sha':'42cf4115167b006e12bbfccd940db6212918cc2a678791b365ac34a651730a8d',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ("        source = restore_typed_entry(c['path'], (ROOT / c['path']).read_text())\n","        source = (ROOT / c['path']).read_text()\n"),
  ]},
 'scripts/tests/test_journal_ui_host_handoff.py':{
  'new_sha':'0a552111b86058e3b7164ceb0a9dc9d538abdfa20d7e9da0055ce548b54ca9c5',
  'old_sha':'59b3ddd9c4467a905f7c8fcc07bd6324046a443eebac94d4f970ed3fff1f8ee7',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ('            source = restore_snapshot(path, restore_typed_entry(path, (ROOT / path).read_text()))\n','            source = restore_snapshot(path, (ROOT / path).read_text())\n'),
   ('            self.assertEqual(hashlib.sha256(restore_snapshot(path, restore_typed_entry(path, (ROOT / path).read_bytes()))).hexdigest(), digest, path)\n','            self.assertEqual(hashlib.sha256(restore_snapshot(path, (ROOT / path).read_bytes())).hexdigest(), digest, path)\n'),
  ]},
 'scripts/tests/test_today_tab_ui.py':{
  'new_sha':'d6414ec3e844c9f71dc72864a883df950f68bb92cdaa42da3bfa1e927eadcbec',
  'old_sha':'9422192c3968dea9eba0158e223b865d028bd92f5b6018f30d38dc2c7a43ed70',
  'pairs':[
   ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n',''),
   ('   s=restore_typed_entry(path,restore_recorded_recipe(path,(ROOT/path).read_text()))\n','   s=restore_recorded_recipe(path,(ROOT/path).read_text())\n'),
  ]},
}
import hashlib
def restore(path,raw):
    path=path.split(':',1)[-1]
    binary=isinstance(raw,bytes)
    if path!='AteUITests/JournalOpenStateUITests.swift':
        if path not in PY_REVERTS:return raw
        text=raw.decode() if binary else raw
        c=PY_REVERTS[path]
        h=hashlib.sha256(text.encode()).hexdigest()
        if h==c['old_sha']:return raw
        assert h==c['new_sha'],path
        for n,o in c['pairs']:
            text=text.replace(n,o)
        assert hashlib.sha256(text.encode()).hexdigest()==c['old_sha'],path
        return text.encode() if binary else text
    text=raw.decode() if binary else raw
    if HELPER_NEW not in text:
        assert text.count(HELPER_OLD)==1
        assert text.count(QUERY_OLD)==6
        assert text.count(ANY_OLD)==4
        return raw
    assert text.count(HELPER_NEW)==1
    assert text.count(QUERY_NEW)==6
    assert text.count(ANY_NEW)==4
    text=text.replace(HELPER_NEW,HELPER_OLD,1)
    text=text.replace(QUERY_NEW,QUERY_OLD)
    text=text.replace(ANY_NEW,ANY_OLD)
    return text.encode() if binary else text
