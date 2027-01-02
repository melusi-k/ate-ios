"""Exact OnDeviceBackend.prewarm off-main-actor slice guard. Static source checks; never native/device proof."""
from pathlib import Path
import hashlib,re,unittest
from promo_grounding_delta import restore as restore_promo_grounding
from sync_permission_delta import restore as restore_sync_permission
from prewarm_off_main_delta import restore,OLD_BACKEND,NEW_BACKEND,OLD_REQUIRED,NEW_REQUIRED,GUARD_FILES
ROOT=Path(__file__).resolve().parents[2]
BACKEND='Ate/Services/OnDeviceBackend.swift'
REQUIRED='scripts/full-unit-required.txt'
NATIVE='AteTests/OnDeviceBackendPrewarmTests.swift'
TESTS=['OnDeviceBackendPrewarmTests/testPrewarmSchedulesTheBlockingLoadOffTheCallingActorAndPublishesOnMain',
       'OnDeviceBackendPrewarmTests/testConcurrentPrewarmCallsScheduleOnlyOneLoad',
       'OnDeviceBackendPrewarmTests/testUnavailableModelSchedulesNoLoad']
class PrewarmOffMainTests(unittest.TestCase):
    def test_exact_inverse_restores_parent_and_rejects_mutants(self):
        for path in [BACKEND,REQUIRED]+sorted(GUARD_FILES):
            current=(ROOT/path).read_bytes()
            parent=restore(path,current)
            self.assertEqual(restore(path,parent),parent,path)
            for mutant in [current+b'// unrelated',current[:-1]]:
                with self.assertRaises(AssertionError):restore(path,mutant)
        source=(ROOT/BACKEND).read_text()
        for mutant in [source.replace(NEW_BACKEND,'',1),source+NEW_BACKEND]:
            with self.assertRaises(AssertionError):restore(BACKEND,mutant)

    def test_prewarm_schedules_the_blocking_load_off_the_calling_actor(self):
        source=(ROOT/BACKEND).read_text()
        body=source.split('@MainActor static func prewarm() {',1)[1].split('    }\n',1)[0]
        # The warm-up load (session creation + model prewarm) lives only in the injectable
        # closure; the @MainActor entry point merely schedules it and publishes the session.
        self.assertNotIn('makeSession(',body)
        self.assertNotIn('s.prewarm()',body)
        self.assertIn('warmTask = Task {',body)
        self.assertIn('let s = await warmSessionLoad()',body)
        self.assertIn('warm = s',body)
        self.assertIn('warming = false',body)
        self.assertLess(body.index('let s = await warmSessionLoad()'),body.index('warm = s'))
        self.assertIn('!warming',body)
        seam=source.split('@MainActor static var warmSessionLoad: @Sendable () async -> LanguageModelSession = {',1)[1].split('    }',1)[0]
        self.assertIn('let s = makeSession(tools: [RegionalDishTool()], input: .prompt)',seam)
        self.assertIn('s.prewarm()',seam)
        self.assertIn('@MainActor static var prewarmIsAvailable: () -> Bool = { isModelAvailable }',source)
        self.assertIn('@MainActor static func resetPrewarmForTesting() { warm = nil; warming = false; warmTask = nil }',source)
        self.assertIn('@available(iOS 26.0, *) @MainActor private(set) static var warmTask: Task<Void, Never>?',source)
        # Causation stays a hypothesis in code comments (reviewer 1 on #672): no stack attribution exists.
        self.assertIn('hypothesis (unverified',source)
        self.assertNotIn('a 14.5s main-actor block while the sheet was open),\n        /// so it runs off the main actor',source)
        # The Add recipe sheet call site is unchanged: still a plain main-actor prewarm() call.
        sheet=(ROOT/'Ate/Views/AddRecipeSheet.swift').read_text()
        self.assertIn('OnDeviceBackend.prewarm()',sheet)
        self.assertIn(OLD_BACKEND,restore(BACKEND,source))
        self.assertNotIn(NEW_BACKEND,restore(BACKEND,source))

    def test_three_native_scheduling_cases_exist_and_are_required(self):
        native=(ROOT/NATIVE).read_text()
        for name in TESTS:
            self.assertIn('func '+name.split('/')[1]+'(',native)
        for token in ['Thread.isMainThread','withCheckedContinuation','waitUntilStarted()','waitUntilReleased()',
                      'control.release()','await OnDeviceBackend.warmTask?.value','XCTAssertNil(OnDeviceBackend.warmTask',
                      'prewarmSessionIsReady','resetPrewarmForTesting()','prewarmIsAvailable = { true }',
                      'prewarmIsAvailable = { false }','@unchecked Sendable','try await super.tearDown()',
                      'hypothesis (unverified']:
            self.assertIn(token,native)
        # Completion synchronization is explicit: no timing-based waiting anywhere in the native test.
        self.assertNotIn('Task.yield()',native)
        self.assertNotIn('Task.sleep',native)
        required=restore_promo_grounding(REQUIRED,restore_sync_permission(REQUIRED,(ROOT/REQUIRED).read_text()))
        parent=restore(REQUIRED,required)
        self.assertEqual(required,parent+'\n'.join(TESTS)+'\n')
        for name in TESTS:
            self.assertIn(name,required)
        routing=(ROOT/'scripts/tests/test_unit_lane_routing.py').read_text()
        for name in TESTS:
            self.assertIn("'"+name+"'",routing)
        self.assertIn('+ snapshot_walk + cook_stall_diag + prewarm_off_main))',routing)
        # Native candidate count evidence: canonical pin keeps 1354 `func test` in AteTests;
        # the merged head adds the 2 cook-stall diagnostics cases plus the 3 above: 1354+2+3=1359.
        total=sum((ROOT/'AteTests'/f).read_text().count('func test') for f in __import__('os').listdir(ROOT/'AteTests') if f.endswith('.swift'))
        # CookPlan cancel-dismiss slice adds 4 CookPlanCancelDismissTests cases: 1359+4=1363.
        # The put_user_recipe transport slice adds 6 SyncGenerationFenceTests cases:
        #   testGenerationAdvanceRefusesThePushAndKeepsTheHeldReceipt,
        #   testSameGenerationPushesAtTheHeldGeneration,
        #   testLocalDeleteReachesThePushAsATombstoneWithNoPayload,
        #   testErrorMappingKeepsAuthenticationOutOfTheContractMessage,
        #   testNoReceiptPostResetUpgradeRefusesInsteadOfUploadingTheLibrary,
        #   testNoReceiptEmptyLibraryIsFirstContactAndIsNotReportedAsAReset
        # 1363+6=1369. The two added cases are the ones the exhaustive-switch fix made
        # reachable: the post-reset upgrade refusal, and first contact on the same shape.
        # Source fidelity (#510) adds 11 IngredientSourceFidelityTests cases:
        #   testCarriesTheSourceWordingWhenThereIsNoConvertibleUnit,
        #   testKeepsAContainerWordAsWritten,
        #   testNormalisesAUnitThatConvertsCleanly,
        #   testReadsFractionsRangesAndGramAmounts,
        #   testEngagementCountsAreNotIngredients,
        #   testFlagsACorruptedQuantity,
        #   testFlagsAnInventedUnitWhereTheSourceHasNone,
        #   testFlagsADuplicatedIngredient,
        #   testAFaithfulCardHasNoGaps,
        #   testEveryConvertibleAliasMapsToItsCanonicalUnit,
        #   testAUnitlessLineNeverProducesAConvertibleUnit
        # 1369+11=1380.
        # The two false positives the F1 fixture caught add two more IngredientSourceFidelityTests
        # cases, one per rule, so neither can come back unnoticed:
        #   testAYearIsNotAQuantity,
        #   testAMethodMentionIsNotASecondListEntry
        # 1380+2=1382.
        # #511 adds 4 PastedPromoGroundingTests cases: the advert refused on the pasted-text and
        # screenshot paths, the grounded-only dish choices, and the shared refusal predicate.
        # #697 adds 5 SyncPermissionRefusalTests cases: the mapping both ways, the real push
        # path, and syncNow keeping the session and the library on a refusal versus a 401.
        # #698 adds 2 more: the same 42501 split on the body message, and that split end to end.
        # The review scoping adds 1 more: a 5xx carrying the authentication text stays unverified.
        self.assertEqual(total,1359+4+6+11+2+4+5+2+1,'1354 canonical candidates + 2 cook-stall + 3 prewarm + 4 cancel-dismiss + 6 sync generation fence + 11 source fidelity cases + 2 source fidelity rule cases + 4 promo grounding cases + 5 sync permission cases + 2 sync 42501 split cases + 1 sync 5xx case')
        # Era composition (merged with the cook-stall era): both imports, and the newer
        # prewarm restore nested innermost wherever both restores appear (newest strips first).
        for gf in ['scripts/tests/test_canonical_goals_property_wait.py',
                   'scripts/tests/test_journal_delete_snapshot.py',
                   'scripts/tests/test_journal_ui_host_handoff.py']:
            text=(ROOT/gf).read_text()
            self.assertIn('from cook_stall_diagnostics_delta import restore as restore_cook_stall_diag',text,gf)
            self.assertIn('from prewarm_off_main_delta import restore as restore_prewarm_off_main',text,gf)
            if 'restore_cook_stall_diag(path, (ROOT / path).' in text or 'restore_cook_stall_diag(path, restore' in text:
                self.assertIn('restore_cook_stall_diag(path, restore_prewarm_off_main(path,',text,gf)
                self.assertNotIn('restore_prewarm_off_main(path, restore_cook_stall_diag(path,',text,gf)
