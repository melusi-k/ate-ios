"""Exact Cook Mode entry stall retained-diagnostics slice."""
OLD_APP='''        SearchFocusDiagnostic.startIfRequested()
        #endif'''
NEW_APP='''        SearchFocusDiagnostic.startIfRequested()
        CookStallDiagnostics.startIfRequested()
        #endif'''
OLD_ROOT='''AnyView(RootView().modifier(CookJournalQAInspector()))'''
NEW_ROOT='''AnyView(RootView().modifier(CookJournalQAInspector()).background { CookStallDiagnosticsHost() })'''
OLD_TEST='''        captureAddTitleQuery = true
        defer { captureAddTitleQuery = false }'''
NEW_TEST='''        captureAddTitleQuery = true
        defer { captureAddTitleQuery = false }
        defer { drainCookStallDiagnostics() }'''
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

    /// Drains the app-side cook-stall diagnostics buffer (emitted only under
    /// -qaAccountJourneyAnimationDiagnostic) into the xcodebuild log, the channel
    /// this job already retains. Bounded and never failing: one existence probe
    /// with a short allowance and no assertions, so the drain can neither hang
    /// nor fail a test whose app never started the sampler.
    private func drainCookStallDiagnostics() {
        let probe = app.descendants(matching: .any)["qaCookStallDiagnosticsBuffer"].firstMatch
        guard probe.waitForExistence(timeout: 2), let rows = probe.value as? String, !rows.isEmpty else { return }
        for row in rows.split(separator: "\\n") { print("QA-DIAG \\(row)") }
    }
'''
MODULE_WRAP='''    from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag
    raw = restore_cook_stall_diag(key, raw)
'''
IMPORT_LINE='''from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag
'''
FRAGMENTS={'Ate/App/AteApp.swift':[(OLD_APP,NEW_APP),(OLD_ROOT,NEW_ROOT)],'AteUITests/AteUITests.swift':[(OLD_TEST,NEW_TEST),(OLD_HELPER,NEW_HELPER)],'scripts/tests/test_journal_delete_snapshot.py':[('''            source = (ROOT / path).read_text()
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])''','''            source = restore_cook_stall_diag(path, (ROOT / path).read_text())
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), entry['current_sha256'])'''),('''        path = 'scripts/full-unit-required.txt'; source = (ROOT / path).read_text(); parent = restore(path, source)''','''        path = 'scripts/full-unit-required.txt'; source = restore_cook_stall_diag(path, (ROOT / path).read_text()); parent = restore(path, source)''')]}
# Purely additive bytes on files whose tails belong to older eras: removal is
# state-tolerant (older-era parent states simply contain none of it).
REMOVALS={'scripts/full-unit-required.txt':['''CookStallDiagnosticsTests/testRowCarriesTheStallMarkers
CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder
'''],'scripts/tests/test_unit_lane_routing.py':['''        cook_stall_diag = ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers', 'CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']
''',''' + cook_stall_diag'''],'scripts/tests/journal_delete_snapshot_delta.py':[MODULE_WRAP],'scripts/tests/live_query_capture_delta.py':[MODULE_WRAP],'scripts/tests/test_journal_delete_snapshot.py':[IMPORT_LINE]}
def restore(path,raw):
    key=path.split(':',1)[-1]
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    for old,new in FRAGMENTS.get(key,[]):
        if new not in text:
            assert text.count(old)==1
            continue
        assert text.count(new)==1
        text=text.replace(new,old,1)
    for added in REMOVALS.get(key,[]):
        if added not in text:
            continue
        assert text.count(added)==1
        text=text.replace(added,'',1)
    return text.encode() if binary else text
