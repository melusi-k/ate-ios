from pathlib import Path
import unittest
from cook_stall_diagnostics_delta import restore,FRAGMENTS,REMOVALS
ROOT=Path(__file__).resolve().parents[2]
class CookStallDiagnosticsGuard(unittest.TestCase):
    def test_sampler_buffer_host_and_drain_present_and_reversible(self):
        diag=(ROOT/'Ate/App/CookStallDiagnostics.swift').read_text()
        for token in ['#if DEBUG','-qaAccountJourneyAnimationDiagnostic','drift_ms=','coversLoading=','main-actor-heartbeat','maxRows = 40','qaCookStallDiagnosticsBuffer','CoverStore.shared.loading.count','@Observable']:
            self.assertIn(token,diag)
        for path,frags in FRAGMENTS.items():
            source=(ROOT/path).read_text()
            parent=restore(path,source)
            for old,new in frags:
                self.assertIn(new,source)
                self.assertIn(old,parent)
                self.assertNotIn(new,parent)
        for path,adds in REMOVALS.items():
            source=(ROOT/path).read_text()
            parent=restore(path,source)
            for added in adds:
                self.assertIn(added,source)
                self.assertNotIn(added,parent)
        for path,frags in FRAGMENTS.items():
            source=(ROOT/path).read_text()
            for mutant in [source.replace(frags[0][1],'',1), source+frags[0][1]]:
                with self.assertRaises(AssertionError):restore(path,mutant)
        for path,adds in REMOVALS.items():
            source=(ROOT/path).read_text()
            with self.assertRaises(AssertionError):restore(path,source+adds[0])
    def test_native_tests_registered(self):
        required=(ROOT/'scripts/full-unit-required.txt').read_text().splitlines()
        for name in ['CookStallDiagnosticsTests/testRowCarriesTheStallMarkers','CookStallDiagnosticsTests/testBufferIsBoundedAndJoinedInOrder']:
            self.assertIn(name,required)
        suite=(ROOT/'AteTests/CookStallDiagnosticsTests.swift').read_text()
        for token in ['@MainActor','CookStallDiagnostics.row','CookStallDiagnosticsBuffer','maxRows + 5','row-6','drift_ms=45250']:
            self.assertIn(token,suite)
        routing=(ROOT/'scripts/tests/test_unit_lane_routing.py').read_text()
        self.assertIn('cook_stall_diag',routing)
