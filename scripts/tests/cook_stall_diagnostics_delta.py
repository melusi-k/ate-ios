"""Exact Cook Mode entry stall retained-diagnostics slice (file export, no AX drain)."""

OLD_APP='''        SearchFocusDiagnostic.startIfRequested()
        #endif'''
NEW_APP='''        SearchFocusDiagnostic.startIfRequested()
        CookStallDiagnostics.startIfRequested()
        #endif'''
OLD_TEST='''        captureAddTitleQuery = true
        defer { captureAddTitleQuery = false }'''
NEW_TEST='''        captureAddTitleQuery = true
        defer { captureAddTitleQuery = false }
        let stallDiagPath = NSTemporaryDirectory().appendingPathComponent("cook-stall-diag-\\(UUID().uuidString).txt")
        defer { drainCookStallDiagnostics(from: stallDiagPath) }'''
OLD_LAUNCH='''            launch(["-qaAccountJourneyAnimationDiagnostic", "-qaAddTitleQueryDiagnostic"])'''
NEW_LAUNCH='''            launch(["-qaAccountJourneyAnimationDiagnostic", "-qaAddTitleQueryDiagnostic", "-qaCookStallDiagnosticsPath", stallDiagPath])'''
OLD_HELPER='''    func shot(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }
'''
NEW_HELPER='''    func shot(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }

    /// Drains the app-side cook-stall diagnostics file (written only under
    /// -qaAccountJourneyAnimationDiagnostic with -qaCookStallDiagnosticsPath) into
    /// the xcodebuild log, the channel this job already retains. No accessibility
    /// query and no assertions: one bounded local file read, so the drain can
    /// neither hang nor fail a test whose app never wrote the file.
    private func drainCookStallDiagnostics(from path: String) {
        guard let data = FileManager.default.contents(atPath: path),
              let text = String(data: data, encoding: .utf8), !text.isEmpty else { return }
        for row in text.split(separator: "\\n") { print("QA-DIAG \\(row)") }
    }
'''
IMPORT_LINE='''from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag
'''
# Single-occurrence OLD->NEW pairs. Every wrapped read puts this era's restore
# INNERMOST (newest era strips first; precedent 54d4ae4e).
FRAGMENTS={
 'Ate/App/AteApp.swift':[(OLD_APP,NEW_APP)],
 'AteUITests/AteUITests.swift':[(OLD_TEST,NEW_TEST),(OLD_LAUNCH,NEW_LAUNCH),(OLD_HELPER,NEW_HELPER)],
 'scripts/tests/test_canonical_goals_property_wait.py':[
  ('''            source = (ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(source).hexdigest(), entry['current_sha256'])''',
   '''            source = restore_cook_stall_diag(path, (ROOT / path).read_bytes())
            self.assertEqual(hashlib.sha256(source).hexdigest(), entry['current_sha256'])'''),
  ('''            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), digest, path)''',
   '''            self.assertEqual(hashlib.sha256(restore_cook_stall_diag(path, (ROOT / path).read_bytes())).hexdigest(), digest, path)''')],
 'scripts/tests/test_journal_delete_snapshot.py':[
  ('''            source = (ROOT / path).read_text()
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])''',
   '''            source = restore_cook_stall_diag(path, (ROOT / path).read_text())
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])'''),
  ('''        path = 'scripts/full-unit-required.txt'; source = (ROOT / path).read_text(); parent = restore(path, source)''',
   '''        path = 'scripts/full-unit-required.txt'; source = restore_cook_stall_diag(path, (ROOT / path).read_text()); parent = restore(path, source)''')],
 'scripts/tests/test_merge_535_inverse_mutations.py':[
  ('''            raw=restore_named_reds(key,restore_progress(key,restore_recorded_recipe(key,(ROOT/contract['path']).read_text())))''',
   '''            raw=restore_named_reds(key,restore_progress(key,restore_recorded_recipe(key,restore_cook_stall_diag(key,(ROOT/contract['path']).read_text()))))''')],
 'scripts/tests/test_merge_536_inverse_mutations.py':[
  ('''            raw=restore_named_reds(key,restore_progress(key,restore_recorded_recipe(key,(ROOT/contract['path']).read_text())))''',
   '''            raw=restore_named_reds(key,restore_progress(key,restore_recorded_recipe(key,restore_cook_stall_diag(key,(ROOT/contract['path']).read_text()))))''')],
 'scripts/tests/test_add_title_query_diagnostic.py':[
  ('''        source=normalize('main:AteUITests/AteUITests.swift', restore_recorded_recipe('main:AteUITests/AteUITests.swift', (ROOT/'AteUITests/AteUITests.swift').read_text()))''',
   '''        source=normalize('main:AteUITests/AteUITests.swift', restore_recorded_recipe('main:AteUITests/AteUITests.swift', restore_cook_stall_diag('main:AteUITests/AteUITests.swift', (ROOT/'AteUITests/AteUITests.swift').read_text())))''')],
 'scripts/tests/test_journal_ui_host_handoff.py':[
  ('''            self.assertEqual(hashlib.sha256(restore_snapshot(path, (ROOT / path).read_bytes())).hexdigest(), digest, path)''',
   '''            self.assertEqual(hashlib.sha256(restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_bytes()))).hexdigest(), digest, path)'''),
  ('''        path = 'scripts/full-unit-required.txt'; source = restore_snapshot(path, (ROOT / path).read_text())''',
   '''        path = 'scripts/full-unit-required.txt'; source = restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_text()))''')],
 'scripts/tests/test_startup_liveness_diagnostic.py':[
  ('''        source=normalize('source:Ate/App/AteApp.swift', (ROOT/'Ate/App/AteApp.swift').read_text())
''',
   '''        source=normalize('source:Ate/App/AteApp.swift', restore_cook_stall_diag('source:Ate/App/AteApp.swift', (ROOT/'Ate/App/AteApp.swift').read_text()))
'''),
  ('''        source=normalize('source:AteUITests/AteUITests.swift', restore_recorded_recipe('source:AteUITests/AteUITests.swift', (ROOT/'AteUITests/AteUITests.swift').read_text()))''',
   '''        source=normalize('source:AteUITests/AteUITests.swift', restore_recorded_recipe('source:AteUITests/AteUITests.swift', restore_cook_stall_diag('source:AteUITests/AteUITests.swift', (ROOT/'AteUITests/AteUITests.swift').read_text())))'''),
  ('''        source=normalize('source:Ate/App/AteApp.swift', (ROOT/'Ate/App/AteApp.swift').read_text()).split('enum StartupLivenessDiagnostic {')[1]''',
   '''        source=normalize('source:Ate/App/AteApp.swift', restore_cook_stall_diag('source:Ate/App/AteApp.swift', (ROOT/'Ate/App/AteApp.swift').read_text())).split('enum StartupLivenessDiagnostic {')[1]''')],
 'scripts/tests/test_all_ui_prompt_source.py':[
  ('''            source=pre_swipe_target(path,restore_recorded_recipe(path,(ROOT/path).read_text()))
''',
   '''            source=pre_swipe_target(path,restore_recorded_recipe(path,restore_cook_stall_diag(path,(ROOT/path).read_text())))
'''),
  ('''            source=pre_swipe_target(path,restore_recorded_recipe(path,(ROOT/path).read_text()));parent=restore(path,source)''',
   '''            source=pre_swipe_target(path,restore_recorded_recipe(path,restore_cook_stall_diag(path,(ROOT/path).read_text())));parent=restore(path,source)'''),
  ('''        s=(ROOT/'AteUITests/AteUITests.swift').read_text()''',
   '''        s=restore_cook_stall_diag('AteUITests/AteUITests.swift',(ROOT/'AteUITests/AteUITests.swift').read_text())''')],
 'scripts/tests/test_today_tab_ui.py':[
  ('''   s=restore_recorded_recipe(path,(ROOT/path).read_text())''',
   '''   s=restore_recorded_recipe(path,restore_cook_stall_diag(path,(ROOT/path).read_text()))''')],
 'scripts/tests/test_passive_receipt_653.py':[
  ('''            self.assertEqual(hashlib.sha256(restore_cook_entry_sample(path, restore_recorded_recipe(path, (ROOT / path).read_bytes()))).hexdigest(), digest, path)''',
   '''            self.assertEqual(hashlib.sha256(restore_cook_entry_sample(path, restore_recorded_recipe(path, restore_cook_stall_diag(path, (ROOT / path).read_bytes())))).hexdigest(), digest, path)''')],
 'scripts/tests/test_named_ui_red_rewrite.py':[
  ('''            source = restore_today_tab_ui(path, restore_recorded_recipe(path, (ROOT/path).read_text()))''',
   '''            source = restore_today_tab_ui(path, restore_recorded_recipe(path, restore_cook_stall_diag(path, (ROOT/path).read_text())))''')],
 'scripts/tests/test_group28_swipe_target.py':[
  ('''        source=(ROOT/'AteUITests/AteUITests.swift').read_text()''',
   '''        source=restore_cook_stall_diag('AteUITests/AteUITests.swift',(ROOT/'AteUITests/AteUITests.swift').read_text())''')],
 'scripts/tests/test_account_journey_diagnostic_535.py':[
  (r'''            s=normalize('source:'+file,restore_recorded_recipe('source:'+file,(ROOT/file).read_text())).replace('["-qaAccountJourneyAnimationDiagnostic"]','').replace(', "-qaPresentationReturnDiagnostic"','').replace('        shot("68-journal-after-native-back-before-original-predicate")\n','')''',
   r'''            s=normalize('source:'+file,restore_recorded_recipe('source:'+file,restore_cook_stall_diag('source:'+file,(ROOT/file).read_text()))).replace('["-qaAccountJourneyAnimationDiagnostic"]','').replace(', "-qaPresentationReturnDiagnostic"','').replace('        shot("68-journal-after-native-back-before-original-predicate")\n','')''')],
 'scripts/tests/test_live_query_capture.py':[
  ('''            source = restore_recorded_recipe(path, (ROOT/path).read_text())''',
   '''            source = restore_recorded_recipe(path, restore_cook_stall_diag(path, (ROOT/path).read_text()))''')]}
# Repeated identical lines: replace ALL occurrences, count pinned.
# Newline-anchored: the 12-space lines contain the 8-space ones as substrings,
# so bare pairs would contaminate each other's counts.
MULTI={
 'scripts/tests/test_journal_ui_host_handoff.py':[
  ('''
            source = restore_snapshot(path, (ROOT / path).read_text())''',
   '''
            source = restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_text()))''',1),
  ('''
        source = restore_snapshot(path, (ROOT / path).read_text())''',
   '''
        source = restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_text()))''',1),
  ('''
        current = restore_snapshot(path, (ROOT / path).read_text())''',
   '''
        current = restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_text()))''',2)]}
# Purely additive bytes: removal is state-tolerant (older-era parent states
# simply contain none of it). Bare import lines stay anchorless so they can
# never collide with another era's anchors.
REMOVALS={
 'scripts/full-unit-required.txt':['''CookStallDiagnosticsTests/testRowCarriesTheStallMarkers
CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder
'''],
 'scripts/tests/test_unit_lane_routing.py':['''        cook_stall_diag = ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers', 'CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']
''',''' + cook_stall_diag'''],
 'scripts/tests/test_canonical_goals_property_wait.py':[IMPORT_LINE],
 'scripts/tests/test_journal_delete_snapshot.py':[IMPORT_LINE],
 'scripts/tests/test_merge_535_inverse_mutations.py':[IMPORT_LINE],
 'scripts/tests/test_merge_536_inverse_mutations.py':[IMPORT_LINE],
 'scripts/tests/test_add_title_query_diagnostic.py':[IMPORT_LINE],
 'scripts/tests/test_journal_ui_host_handoff.py':[IMPORT_LINE],
 'scripts/tests/test_startup_liveness_diagnostic.py':[IMPORT_LINE],
 'scripts/tests/test_all_ui_prompt_source.py':[IMPORT_LINE],
 'scripts/tests/test_today_tab_ui.py':[IMPORT_LINE],
 'scripts/tests/test_passive_receipt_653.py':[IMPORT_LINE],
 'scripts/tests/test_named_ui_red_rewrite.py':[IMPORT_LINE],
 'scripts/tests/test_group28_swipe_target.py':[IMPORT_LINE],
 'scripts/tests/test_account_journey_diagnostic_535.py':[IMPORT_LINE],
 'scripts/tests/test_live_query_capture.py':[IMPORT_LINE]}
# Whole-file pins (candidate/current plus exact base inverse) for every file
# this era modifies. Filled once the tree settles; guard enforces both sides
# and rejects unrelated mutations.
PINS={
 "Ate/App/AteApp.swift": {
  "current_sha256": "ec6d8df5eb7afd4f0339ed7402deef800aec7becaa720749a19e35288a2bc232",
  "parent_sha256": "18b378d3f4807a44efe8632bdbdb1f68746becbeaf7c713e019864e32f92fad9"
 },
 "AteUITests/AteUITests.swift": {
  "current_sha256": "7cb8c21afdfbbd1b0fff4910c93938b717e56f0c88b8004fe6b6a7fd9c89dc63",
  "parent_sha256": "eed9b0924d3a317b044b02a6ead4229c74d62270d691b16427360d3f7caa315d"
 },
 "scripts/full-unit-required.txt": {
  "current_sha256": "ca11a1db4db06c2c3d18af91fd5ea27d52dffb7a1590e2050c63b296bad1f195",
  "parent_sha256": "018b97c35592b2f49d76829af09689f9ad44e0ae0a7fc94c3eb14f72a2ad66be"
 },
 "scripts/tests/test_account_journey_diagnostic_535.py": {
  "current_sha256": "78bebc41675c5d71608c72bfb3783ee90d97911b860595d48e269d4f56088976",
  "parent_sha256": "7e0876a5abcbd064c1cc09d73af3f3eab4c4d6a98bf7c1737d06d3995e0f4035"
 },
 "scripts/tests/test_add_title_query_diagnostic.py": {
  "current_sha256": "24798c94e3adc5cd01c4c598306afdf996bb7fb718e9a0d985cbd254e84987e5",
  "parent_sha256": "3604564e78a5d6f6699c165bf93ddc6e71e9e56e7d6d094f7ae6a8db87c36d2c"
 },
 "scripts/tests/test_all_ui_prompt_source.py": {
  "current_sha256": "aa6c6d0695f87e156c702be3c9f5176daaa269ae51e04efcde0884febac3bf9d",
  "parent_sha256": "786cb1c3269c4cd315855207a4b6fc75aec4f08e6892adf4d5e81cd24f5f6c87"
 },
 "scripts/tests/test_canonical_goals_property_wait.py": {
  "current_sha256": "f76ef626e60990b23dfba5e78495328e88b6ad37b1f6a08d8945ddb6065a6f2b",
  "parent_sha256": "f6382f646a97ef0e154484b268856e9f8ee40a033a2477159222c33e1c4ff9e6"
 },
 "scripts/tests/test_group28_swipe_target.py": {
  "current_sha256": "20e2f146eeecbb4633daffe2dc6426458338967c6d36390c910bb2f47379651e",
  "parent_sha256": "1fb80d4ad2b7cd7946a4e30bd0ee94271a6a3d095909a92f133d3a3f7e073d89"
 },
 "scripts/tests/test_journal_delete_snapshot.py": {
  "current_sha256": "a1f2b88e59084233b8f7b0bdb872968fb545af50bdbf7b3f0d05a3faac1a2e71",
  "parent_sha256": "0bddbaa412f483994993718f0ab2cf606de4b84a66b17e78eef07f0529980196"
 },
 "scripts/tests/test_journal_ui_host_handoff.py": {
  "current_sha256": "4599bec37bf1b0e3d6310c72479bcbaeee247438a68ca3dbeb32b5fd5e200dc1",
  "parent_sha256": "59b3ddd9c4467a905f7c8fcc07bd6324046a443eebac94d4f970ed3fff1f8ee7"
 },
 "scripts/tests/test_live_query_capture.py": {
  "current_sha256": "9d6f7a450442c0d5c20c88444a71c012bcc7c97be10b8953f906f5acf4e54129",
  "parent_sha256": "91fd91002b3c88f893ad32b277efa7cfaeef6e46eb5eb8d1261af29677350092"
 },
 "scripts/tests/test_merge_535_inverse_mutations.py": {
  "current_sha256": "127d5d4af6feb32a49ce6b95dba3388dd52738371223adaceca574da2e6a3e24",
  "parent_sha256": "bc05121ef18b1db64a61c076dfe511bb8a4cdc584cb9da8da994d6a17b0aba63"
 },
 "scripts/tests/test_merge_536_inverse_mutations.py": {
  "current_sha256": "02d4e98da8152c3ea25b886c0c3928560e04ba2703664aeb99ed08c282ed3525",
  "parent_sha256": "32ba0df5ba24e6d021c7b045d61bd5552a7509662d780ac24e9942ec66549953"
 },
 "scripts/tests/test_named_ui_red_rewrite.py": {
  "current_sha256": "12e21c11ddafa3eeab6bdd59c33fd0837fc7e66ebb528535f6154dacda76696f",
  "parent_sha256": "aeef16a582a04dcf3b84f337df1e6600c5a4c369dfd3161361001550c1406402"
 },
 "scripts/tests/test_passive_receipt_653.py": {
  "current_sha256": "348d463b435c00eec0d64b870355acb5574b3344020c65222e55b134f723ff67",
  "parent_sha256": "ecbfec266708aa97d7d5627dcc096ea433926eb72ab9f343b44303a3b796cc9c"
 },
 "scripts/tests/test_startup_liveness_diagnostic.py": {
  "current_sha256": "2d96530d8b3594c61083f9b13b9ef6ab610c552b5134536324d66f7c0e2297c1",
  "parent_sha256": "ecb4c8dee86b4cc84f150ee4b2dd62ccf78a5b988fed6671d5a55fdf377d5a3d"
 },
 "scripts/tests/test_today_tab_ui.py": {
  "current_sha256": "63dae2e13eb320c6e3c15748305cf3a7cbe1259242bb409a3bb6a9596359fa56",
  "parent_sha256": "9422192c3968dea9eba0158e223b865d028bd92f5b6018f30d38dc2c7a43ed70"
 },
 "scripts/tests/test_unit_lane_routing.py": {
  "current_sha256": "bd05b05f8e8844701057b13880db4362acf00ac4520800bc2823c53a0a87508e",
  "parent_sha256": "a5413cf1167700012b493933cb83bd4cc57cb8c1366ee7264fc77cf604af37e8"
 }
}
def restore(path,raw):
    key=path.split(':',1)[-1]
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    for old,new in FRAGMENTS.get(key,[]):
        if new not in text:
            assert text.count(old)==1
            continue
        assert text.count(new)==1
        text=text.replace(new,old,1)
    for old,new,n in MULTI.get(key,[]):
        if new not in text:
            assert text.count(old)==n
            continue
        assert text.count(new)==n
        text=text.replace(new,old)
    for added in REMOVALS.get(key,[]):
        if added not in text:
            continue
        assert text.count(added)==1
        text=text.replace(added,'',1)
    return text.encode() if binary else text
