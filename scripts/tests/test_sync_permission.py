"""#697 sync permission refusal: source/inverse guards. Not native device or Swift proof."""
from pathlib import Path
import hashlib, json, unittest
from sync_permission_delta import restore
from keyboard_probe_delta import restore as restore_keyboard_probe

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / 'scripts/tests/sync_permission_inverse.json'
FIXTURE_SHA = 'f92a78c6bb5b3e69a59937306b40102332fc9798d1d113e9a697941c3d2c5dbf'

NATIVE = [
    'SyncPermissionRefusalTests/testPermissionRefusalIsItsOwnFailureNotASessionExpiry',
    'SyncPermissionRefusalTests/testGenuine401KeepsTheSessionExpiredMapping',
    'SyncPermissionRefusalTests/testRealPushPathSurfacesThePermissionRefusalAsItsOwnError',
    'SyncPermissionRefusalTests/testSyncNowKeepsTheSessionAndTheLibraryWhenTheWriteIsRefused',
    'SyncPermissionRefusalTests/testSyncNowStillExpiresTheSessionOnAGenuine401',
]


class SyncPermissionGuard(unittest.TestCase):
    def contract(self):
        raw = PAYLOAD.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE_SHA, 'sync permission inverse changed')
        return json.loads(raw)

    def test_exact_inverse_reconstructs_every_parent(self):
        for path, entry in self.contract().items():
            live = restore_keyboard_probe(path, (ROOT / path).read_text())
            self.assertEqual(hashlib.sha256(live.encode()).hexdigest(), entry['current_sha'], path)
            for fragment in entry['fragments']:
                self.assertEqual(live.count(fragment['new']), fragment.get('count', 1), path)
                self.assertTrue(fragment['new'], path)
            parent = restore(path, live)
            self.assertNotEqual(parent, live, path)
            self.assertEqual(hashlib.sha256(parent.encode()).hexdigest(), entry['parent_sha'], path)
            self.assertEqual(restore(path, parent), parent, path)
            unrelated = live + '\n// unrelated\n'
            self.assertEqual(restore(path, unrelated), unrelated, path)

    def test_status_and_body_code_are_read_separately(self):
        svc = (ROOT / 'Ate/Store/AccountDataResetService.swift').read_text()
        self.assertIn('let authenticationRequired = pgcode == "42501" && (message ?? "").lowercased().contains("authentication required")', svc)
        self.assertIn('if code >= 500 { throw ResetRPCError.outcomeUnverified(message ?? "HTTP \(code)") }', svc,
                      'a server failure keeps its own arm, so the auth text cannot clear a session from a 5xx')
        self.assertLess(svc.index('if code >= 500 { throw ResetRPCError.outcomeUnverified'),
                        svc.index('let authenticationRequired'),
                        'the 5xx arm is decided on status before any body code can claim it')
        self.assertLess(svc.index('if code >= 500 { throw ResetRPCError.outcomeUnverified'),
                        svc.index('if code == 403 || pgcode == "42501"'),
                        'and before the permission arm too')
        self.assertIn('if code == 401 || authenticationRequired { throw ResetRPCError.unauthorized }', svc)
        self.assertIn('if code == 403 || pgcode == "42501" { throw ResetRPCError.permissionDenied(message) }', svc)
        self.assertLess(svc.index('if code == 401 || authenticationRequired'),
                        svc.index('if code == 403 || pgcode == "42501"'),
                        'the same code splits on the body message: authentication stays the session')
        self.assertIn('case permissionDenied(String?)', svc)
        self.assertNotIn('if code == 401 || code == 403 || pgcode == "42501"', svc,
                         'the collapsed mapping is the defect this fixes')

    def test_permission_refusal_is_its_own_sync_error(self):
        sync = (ROOT / 'Ate/Services/Sync.swift').read_text()
        self.assertIn('case permissionDenied(String?)', sync)
        self.assertIn('case .permissionDenied(let d): self = .permissionDenied(d)', sync)
        self.assertIn('self = (d?.lowercased().contains("authentication required") ?? true) ? .unauthorized : .permissionDenied(d)', sync,
                      'an unmapped 42501 with no message keeps the session path, as the existing fence test requires')
        self.assertIn('case .http(403, let d): self = .permissionDenied(d)', sync)
        self.assertIn('case .http(401, _): self = .unauthorized', sync)

    def test_the_refusal_never_reaches_the_session_expired_path(self):
        store = (ROOT / 'Ate/Store/AppStore.swift').read_text()
        arm = store.split('} catch SyncError.permissionDenied(let detail) {', 1)
        self.assertEqual(len(arm), 2, 'the refusal has its own catch arm')
        body = arm[1].split('} catch SyncError.unauthorized {', 1)[0]
        code = '\n'.join(l for l in body.splitlines() if not l.strip().startswith('//'))
        self.assertNotIn('expireSession()', code, 'a refused write must never clear the session')
        self.assertNotIn('sessionExpired = true', code)
        self.assertIn('syncState = .failed(message)', body)
        self.assertLess(store.index('} catch SyncError.permissionDenied'),
                        store.index('} catch SyncError.unauthorized'),
                        'the refusal is answered before the session-expiry arm')
        self.assertIn('static let syncPermissionDeniedMessage =', store)

    def test_reset_path_keeps_its_existing_answer_for_a_refusal(self):
        coordinator = (ROOT / 'Ate/Store/ClearAllResetCoordinator.swift').read_text()
        self.assertIn('case .unauthorized, .permissionDenied(_):', coordinator)
        self.assertIn('Sign in again to clear your ate account data. Nothing has been cleared.', coordinator)

    def test_native_fixture_exists_and_is_required_in_the_full_unit_suite(self):
        native = (ROOT / 'AteTests/SyncPermissionRefusalTests.swift').read_text()
        for token in ['"code":"42501","message":"permission denied for table user_recipes"',
                      '"code":"PGRST301","message":"JWT expired"',
                      'XCTAssertEqual(e, .permissionDenied("permission denied for table user_recipes")',
                      'XCTAssertEqual(e, .unauthorized',
                      'XCTAssertNotNil(store.session',
                      'XCTAssertFalse(store.sessionExpired',
                      'XCTAssertNil(store.session',
                      'XCTAssertTrue(store.sessionExpired',
                      'XCTAssertTrue(store.recipes.contains { $0.id == "only-here" }',
                      '"code":"42501","message":"Authentication required"',
                      'XCTAssertEqual(e, .unauthorized, "42501 carrying Authentication required is the session, not the grant")',
                      'func testAuthenticationRequired42501StillTakesTheSessionExpiredPath() async {',
                      'func testServerFailureCarryingTheAuthenticationTextStaysUnverified() async {',
                      'XCTAssertEqual(e, .outcomeUnverified("Authentication required")']:
            self.assertIn(token, native)
        required = (ROOT / 'scripts/full-unit-required.txt').read_text().splitlines()
        for name in NATIVE:
            self.assertIn(name, required)


if __name__ == '__main__':
    unittest.main()
