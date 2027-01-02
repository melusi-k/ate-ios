"""Reverse only this slice's own bytes: OnDeviceBackend.prewarm warm-up load moved off the main actor."""
import hashlib
OLD_BACKEND='''    #if canImport(FoundationModels)
    /// Sessions kept per recipe id so Ask Ate ("Make this vegan") revises the card in the SAME conversation.
    @available(iOS 26.0, *) @MainActor private static var sessions: [String: LanguageModelSession] = [:]
    @available(iOS 26.0, *) @MainActor private static var warm: LanguageModelSession?
    #endif

    /// Called when the Add recipe sheet opens: loads the model + prompt-instructions prefix ahead of the tap.
    @MainActor static func prewarm() {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *), isModelAvailable, warm == nil {
            let s = makeSession(tools: [RegionalDishTool()], input: .prompt)
            s.prewarm()
            warm = s
        }
        #endif
    }
'''
NEW_BACKEND='''    #if canImport(FoundationModels)
    /// Sessions kept per recipe id so Ask Ate ("Make this vegan") revises the card in the SAME conversation.
    @available(iOS 26.0, *) @MainActor private static var sessions: [String: LanguageModelSession] = [:]
    @available(iOS 26.0, *) @MainActor private static var warm: LanguageModelSession?
    /// Single-flight marker for the warm-up load below.
    @available(iOS 26.0, *) @MainActor private static var warming = false
    /// Test seam: the blocking warm-up load (session creation + model prewarm). prewarm() runs it
    /// OFF the main actor; only publishing the finished session touches the main actor.
    @available(iOS 26.0, *) @MainActor static var warmSessionLoad: @Sendable () async -> LanguageModelSession = {
        let s = makeSession(tools: [RegionalDishTool()], input: .prompt)
        s.prewarm()
        return s
    }
    /// Test seam: the availability gate, so scheduling tests need no real model.
    @MainActor static var prewarmIsAvailable: () -> Bool = { isModelAvailable }
    /// Test-only view/reset for the warm-up state; production paths use `warm`/`warming` directly.
    @available(iOS 26.0, *) @MainActor static var prewarmSessionIsReady: Bool { warm != nil }
    /// The scheduled warm-up task, exposed so tests can join it before asserting or resetting.
    @available(iOS 26.0, *) @MainActor private(set) static var warmTask: Task<Void, Never>?
    @available(iOS 26.0, *) @MainActor static func resetPrewarmForTesting() { warm = nil; warming = false; warmTask = nil }
    #endif

    /// Called when the Add recipe sheet opens: loads the model + prompt-instructions prefix ahead of the tap.
    /// The load can block for seconds, so it must not hold the main actor: on CI run 46302636885 the main
    /// actor was occupied 75.0-89.5s while the Add recipe sheet was open, and this load is the leading
    /// hypothesis (unverified: no stack attribution exists, and the fast later generation does not prove
    /// a warmed session was used). Only publishing the session touches the main actor.
    @MainActor static func prewarm() {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *), prewarmIsAvailable(), warm == nil, !warming {
            warming = true
            warmTask = Task {
                let s = await warmSessionLoad()
                warm = s
                warming = false
            }
        }
        #endif
    }
'''
OLD_REQUIRED='''JournalDeleteSnapshotWalkTests/testMismatchedLabelsDisabledAliasesAndFramesStayVisible
CookStallDiagnosticsTests/testRowCarriesTheStallMarkers
CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder'''
NEW_REQUIRED=OLD_REQUIRED+'''
OnDeviceBackendPrewarmTests/testPrewarmSchedulesTheBlockingLoadOffTheCallingActorAndPublishesOnMain
OnDeviceBackendPrewarmTests/testConcurrentPrewarmCallsScheduleOnlyOneLoad
OnDeviceBackendPrewarmTests/testUnavailableModelSchedulesNoLoad'''
BACKEND_PARENT_SHA='a81f1265e460122fc634baa776fa89e24a4b098a426d626474ea2ff1d2cbe22f'
REQUIRED_PARENT_SHA='ca11a1db4db06c2c3d18af91fd5ea27d52dffb7a1590e2050c63b296bad1f195'
def restore(path,raw):
    from sync_permission_delta import restore as restore_sync_permission
    raw = restore_sync_permission(path, raw)
    from promo_grounding_delta import restore as restore_promo_grounding
    raw=restore_promo_grounding(path.split(':',1)[-1],raw)
    key=path.split(':',1)[-1]
    if key=='Ate/Services/OnDeviceBackend.swift':old,new,parent_sha=OLD_BACKEND,NEW_BACKEND,BACKEND_PARENT_SHA
    elif key=='scripts/full-unit-required.txt':old,new,parent_sha=OLD_REQUIRED,NEW_REQUIRED,REQUIRED_PARENT_SHA
    elif key in GUARD_FILES:return _restore_guard(key,raw)
    else:return raw
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    if new not in text:
        assert text.count(old)==1
        assert hashlib.sha256(text.encode()).hexdigest()==parent_sha
        return raw
    assert text.count(new)==1
    text=text.replace(new,old,1)
    assert hashlib.sha256(text.encode()).hexdigest()==parent_sha
    return text.encode() if binary else text

GUARD_FILES={
 'scripts/tests/test_journal_delete_snapshot.py':('c88ffb28e6ffae0003483fe5f8ae05c7d06fcd348274a13068f188de9f5b1382',[
  ('hashlib.sha256(restore_goals(path, restore_cook_stall_diag(path, (ROOT / path).read_bytes())))',
   'hashlib.sha256(restore_goals(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_bytes()))))',1),
  ("path = 'scripts/full-unit-required.txt'; source = restore_cook_stall_diag(path, (ROOT / path).read_text());",
   "path = 'scripts/full-unit-required.txt'; source = restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_text()));",1),
  ('            source = restore_cook_stall_diag(path, (ROOT / path).read_text())',
   '            source = restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_text()))',1),
  ('        current = (ROOT / path).read_text();',
   '        current = restore_prewarm_off_main(path, (ROOT / path).read_text());',1),
  ("        path = 'project.yml'; source = (ROOT / path).read_text();",
   "        path = 'project.yml'; source = restore_prewarm_off_main(path, (ROOT / path).read_text());",1),
  ('from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag\nfrom canonical_goals_property_wait_delta import restore as restore_goals\n',
   'from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag\nfrom canonical_goals_property_wait_delta import restore as restore_goals\nfrom prewarm_off_main_delta import restore as restore_prewarm_off_main\n',1),
 ]),
 'scripts/tests/test_journal_ui_host_handoff.py':('4599bec37bf1b0e3d6310c72479bcbaeee247438a68ca3dbeb32b5fd5e200dc1',[
  ('restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_text()))',
   'restore_snapshot(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_text())))',5),
  ('from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag\n',
   'from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag\nfrom prewarm_off_main_delta import restore as restore_prewarm_off_main\n',1),
 ]),
 'scripts/tests/test_unit_lane_routing.py':('bd05b05f8e8844701057b13880db4362acf00ac4520800bc2823c53a0a87508e',[
  ("        cook_stall_diag = ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers', 'CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']\n        union = list(dict.fromkeys(expected + additions + root_regressions + generation + inputs + source_native_regressions + metadata + deadline + source_required + verified_paste + caption_paste + streaming + content_admission + heading_fix + ui_fixtures + sync_overflow + inline_caption + multiline_caption + row_style + source_review + refusal_wording + discovery_entry + today_home + journal_edit + snapshot_walk + cook_stall_diag))\n",
   "        cook_stall_diag = ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers', 'CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']\n        prewarm_off_main = ['OnDeviceBackendPrewarmTests/testPrewarmSchedulesTheBlockingLoadOffTheCallingActorAndPublishesOnMain', 'OnDeviceBackendPrewarmTests/testConcurrentPrewarmCallsScheduleOnlyOneLoad', 'OnDeviceBackendPrewarmTests/testUnavailableModelSchedulesNoLoad']\n        union = list(dict.fromkeys(expected + additions + root_regressions + generation + inputs + source_native_regressions + metadata + deadline + source_required + verified_paste + caption_paste + streaming + content_admission + heading_fix + ui_fixtures + sync_overflow + inline_caption + multiline_caption + row_style + source_review + refusal_wording + discovery_entry + today_home + journal_edit + snapshot_walk + cook_stall_diag + prewarm_off_main))\n",1),
 ]),
}
# Newer-era unwrap (journal-typed-query #667 merged after this era): state-tolerant
# reversal of that era's wraps inside the shared guard files, applied before this
# era's strict fragments so they keep seeing this era's two states. BASE_SHA pins
# the third exact state (pre-#671 bytes) reached when the typed era's restore has
# already stripped all three eras in a composed call chain.
TYPED_UNWRAP={
 'scripts/tests/test_journal_delete_snapshot.py':[
  ('restore_cook_stall_diag(path, restore_prewarm_off_main(path, restore_typed_entry(path, (ROOT / path).read_text())))',
   'restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_text()))',1),
  ('restore_goals(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, restore_typed_entry(path, (ROOT / path).read_bytes()))))',
   'restore_goals(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_bytes())))',1),
  ('current = restore_prewarm_off_main(path, restore_typed_entry(path, (ROOT / path).read_text()));',
   'current = restore_prewarm_off_main(path, (ROOT / path).read_text());',1),
  ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n','',1)],
 'scripts/tests/test_journal_ui_host_handoff.py':[
  ('restore_snapshot(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, restore_typed_entry(path, (ROOT / path).read_text()))))',
   'restore_snapshot(path, restore_cook_stall_diag(path, restore_prewarm_off_main(path, (ROOT / path).read_text())))',1),
  ('restore_snapshot(path, restore_cook_stall_diag(path, restore_typed_entry(path, (ROOT / path).read_bytes())))',
   'restore_snapshot(path, restore_cook_stall_diag(path, (ROOT / path).read_bytes()))',1),
  ('from journal_entry_typed_query_delta import restore as restore_typed_entry\n','',1)]}
BASE_SHA={
 'scripts/tests/test_journal_delete_snapshot.py':'0bddbaa412f483994993718f0ab2cf606de4b84a66b17e78eef07f0529980196',
 'scripts/tests/test_journal_ui_host_handoff.py':'59b3ddd9c4467a905f7c8fcc07bd6324046a443eebac94d4f970ed3fff1f8ee7',
 'scripts/tests/test_unit_lane_routing.py':'a5413cf1167700012b493933cb83bd4cc57cb8c1366ee7264fc77cf604af37e8'}
def unwrap_typed(path,text):
    for nested,unwrapped,n in TYPED_UNWRAP.get(path,[]):
        if nested not in text:
            continue
        assert text.count(nested)==n,(path,nested[:60])
        text=text.replace(nested,unwrapped)
    return text
def _restore_guard(path,raw):
    parent_sha,frags=GUARD_FILES[path]
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    text=unwrap_typed(path,text)
    if all(new not in text for _,new,_ in frags):
        assert hashlib.sha256(text.encode()).hexdigest() in (parent_sha,BASE_SHA[path])
        return text.encode() if binary else text
    for old,new,n in sorted(frags,key=lambda f:-len(f[1])):
        assert text.count(new)==n
        text=text.replace(new,old)
    assert hashlib.sha256(text.encode()).hexdigest()==parent_sha
    return text.encode() if binary else text
