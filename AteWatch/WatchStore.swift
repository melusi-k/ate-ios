import Foundation
import Observation
import WatchConnectivity
import WatchKit
import WidgetKit

/// Watch-side state: Supabase session, offline cache, REST sync and the phone bridge.
@Observable
@MainActor
final class WatchStore: NSObject {
    var session: WatchBridgePayload.Session?
    var recipes: [WatchRecipe] = []
    var shopping: [WatchShoppingItem] = []
    var phoneCook: [WatchBridgePayload.CookMirror] = []
    var status: String?
    var loading = false
    var pendingEmail: String?

    private let base: URL? = (Bundle.main.object(forInfoDictionaryKey: "AteSupabaseURL") as? String).flatMap(URL.init(string:))
    private let key = (Bundle.main.object(forInfoDictionaryKey: "AteSupabasePublishableKey") as? String) ?? ""
    private let cacheURL = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("watch-cache.json")
    /// A generation is only meaningful for the account it was read under. It is stored with
    /// its owner and read back only while that owner is the signed-in user, so a session swap
    /// can never send one account's generation under another account's token.
    private struct GenerationReceipt: Codable { var ownerID: String; var generation: Int64 }
    private var receipt: GenerationReceipt? {
        didSet {
            if let r = receipt, let d = try? JSONEncoder().encode(r) { UserDefaults.standard.set(d, forKey: "ate.watch.generation") }
            else { UserDefaults.standard.removeObject(forKey: "ate.watch.generation") }
        }
    }
    /// The generation for the CURRENT session, or nil when this watch has not seen one.
    private var generation: Int64? {
        guard let receipt, receipt.ownerID == session?.userID else { return nil }
        return receipt.generation
    }
    private func adopt(generation: Int64) {
        guard let owner = session?.userID else { receipt = nil; return }
        receipt = GenerationReceipt(ownerID: owner, generation: generation)
    }
    /// A refusal from the RPC, with the PostgREST/Postgres code so 40001 (stale generation)
    /// and 42501 (contract) can be told apart from an ordinary network failure.
    private struct RPCError: Error { let code: Int; let pgCode: String?; let message: String }
    private struct Cache: Codable { var recipes: [WatchRecipe]; var shopping: [WatchShoppingItem] }

    /// Writer seam (#245, lane 3): production watch wiring injects the real boundary
    /// before ordinary use; `.legacy` preserves today's behavior exactly.
    @ObservationIgnored var writerBoundary: WatchWriterBoundary = .legacy

    override init() {
        super.init()
        if let d = UserDefaults.standard.data(forKey: "ate.watch.session") { session = try? JSONDecoder().decode(WatchBridgePayload.Session.self, from: d) }
        if let d = UserDefaults.standard.data(forKey: "ate.watch.generation") { receipt = try? JSONDecoder().decode(GenerationReceipt.self, from: d) }
        if let d = try? Data(contentsOf: cacheURL), let c = try? JSONDecoder().decode(Cache.self, from: d) { recipes = c.recipes; shopping = c.shopping }
        if WCSession.isSupported() { WCSession.default.delegate = self; WCSession.default.activate() }
    }

    var signedIn: Bool { session != nil }

    @discardableResult
    private func setSession(_ s: WatchBridgePayload.Session?) -> Bool {
        (try? writerBoundary.withEffect {
            // A session change invalidates every in-flight network result (epoch fence).
            writerBoundary.invalidateEpoch()
            if s?.userID != session?.userID { receipt = nil }
            session = s
            UserDefaults.standard.set(s.flatMap { try? JSONEncoder().encode($0) }, forKey: "ate.watch.session")
            return true
        }) == true
    }
    private func saveCache() {
        try? writerBoundary.withEffect {
            if let d = try? JSONEncoder().encode(Cache(recipes: recipes, shopping: shopping)) { try? d.write(to: cacheURL, options: .atomic) }
        }
    }

    // MARK: HTTP
    private func send(_ url: URL, method: String = "POST", body: Any?, bearer: String? = nil, prefer: String? = nil) async throws -> Data {
        var r = URLRequest(url: url); r.httpMethod = method; r.timeoutInterval = 20
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.setValue(key, forHTTPHeaderField: "apikey")
        if let bearer { r.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization") }
        if let prefer { r.setValue(prefer, forHTTPHeaderField: "Prefer") }
        if let body { r.httpBody = try JSONSerialization.data(withJSONObject: body) }
        let (d, resp) = try await URLSession.shared.data(for: r)
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else {
            let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
            throw NSError(domain: "ate", code: code, userInfo: [NSLocalizedDescriptionKey:
                (j?["msg"] as? String) ?? (j?["error_description"] as? String) ?? (j?["message"] as? String) ?? "Request failed (\(code))"])
        }
        return d
    }
    /// One RPC call. Unlike `send`, a refusal carries its PostgREST/Postgres code, because
    /// 40001 and 42501 are states this watch has to act on, not generic failures.
    private func rpc(_ name: String, base: URL, body: Any, bearer: String) async throws -> Data {
        var r = URLRequest(url: base.appendingPathComponent("rest/v1/rpc/\(name)"))
        r.httpMethod = "POST"; r.timeoutInterval = 20
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.setValue(key, forHTTPHeaderField: "apikey")
        r.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization")
        r.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (d, resp) = try await URLSession.shared.data(for: r)
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if (200..<300).contains(code) { return d }
        let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
        throw RPCError(code: code, pgCode: j?["code"] as? String,
                       message: (j?["message"] as? String) ?? "Request failed (\(code))")
    }

    private func parseSession(_ d: Data) -> WatchBridgePayload.Session? {
        guard let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any],
              let at = j["access_token"] as? String, let rt = j["refresh_token"] as? String,
              let u = j["user"] as? [String: Any], let id = u["id"] as? String else { return nil }
        let exp = (j["expires_at"] as? Double) ?? Date().timeIntervalSince1970 + ((j["expires_in"] as? Double) ?? 3600)
        return .init(accessToken: at, refreshToken: rt, expiresAt: exp, userID: id, email: (u["email"] as? String) ?? "")
    }

    // MARK: Sign-in (email code)
    func requestCode(email: String) async {
        guard let base else { status = "Cloud isn't configured in this build."; return }
        let (url, body) = WatchAuthRequests.otp(base: base, email: email)
        do { _ = try await send(url, body: body); pendingEmail = email; status = "Code sent to \(email)" }
        catch { status = error.localizedDescription }
    }
    func verify(code: String) async {
        guard let base, let email = pendingEmail else { return }
        let (url, body) = WatchAuthRequests.verify(base: base, email: email, code: code)
        let epoch = writerBoundary.captureEpoch()
        do {
            let d = try await send(url, body: body)
            guard let s = parseSession(d) else { status = "Couldn't read the session."; return }
            // Epoch re-check after the network await: a sign-out during verification
            // must not be undone by the stale reply.
            guard (try? writerBoundary.validateEpoch(epoch)) != nil else { return }
            setSession(s); pendingEmail = nil; status = nil
            await refresh()
        } catch { status = error.localizedDescription }
    }
    func signOut() {
        try? writerBoundary.withEffect {
            setSession(nil); recipes = []; shopping = []; receipt = nil; saveCache()
        }
    }

    private func validToken() async -> String? {
        guard var s = session, let base else { return nil }
        if WatchAuthRequests.needsRefresh(expiresAt: s.expiresAt) {
            let epoch = writerBoundary.captureEpoch()
            guard let d = try? await send(WatchAuthRequests.refreshURL(base: base), body: ["refresh_token": s.refreshToken]),
                  let n = parseSession(d), n.userID == s.userID else { status = "Session expired - sign in again."; return nil }
            // Epoch re-check after the network await: only the current session may be written.
            guard (try? writerBoundary.validateEpoch(epoch)) != nil else { return nil }
            guard setSession(n) else { status = "Couldn't update your sign-in. Try again."; return nil }
            s = n
        }
        return s.accessToken
    }

    // MARK: Sync
    func refresh() async {
        guard let base else { return }
        loading = true; defer { loading = false }
        // Read the generation before the rows, so a write queued behind this refresh cannot
        // carry a generation the server has already moved past.
        if let token = await validToken(),
           let d = try? await rpc("account_data_snapshot", base: base, body: [:], bearer: token) {
            struct GenerationOnly: Decodable { let generation: Int64 }
            if let g = try? JSONDecoder().decode(GenerationOnly.self, from: d) { adopt(generation: g.generation) }
        }
        do {
            try await writerBoundary.publishAfterToken(token: { await validToken() }, isCurrentToken: { session?.accessToken == $0 }, fetch: { token in
                let d = try await send(WatchAuthRequests.rowsURL(base: base), method: "GET", body: nil, bearer: token)
                return WatchRows.decode(try JSONDecoder().decode([WatchRow].self, from: d))
            }, publish: { out in
                recipes = out.recipes; shopping = out.shopping; saveCache(); status = nil
            })
        } catch WatchWriterBoundary.Failure.staleEpoch {
            // Dropped stale result: the current session's refresh owns the state.
        } catch WatchWriterBoundary.Failure.effectNotPerformed, WatchWriterBoundary.Failure.repeatedEffect {
            // A boundary defect is not a network failure: never claim "offline".
            status = "Couldn't refresh your recipes. Try again."
        } catch { status = "Offline — showing saved recipes." }
    }

    func toggle(_ item: WatchShoppingItem) async {
        let (n, row) = WatchRows.toggled(item, nowMs: Int64(Date().timeIntervalSince1970 * 1000))
        do {
            try writerBoundary.withEffect {
                if let i = shopping.firstIndex(where: { $0.id == item.id }) { shopping[i] = n }
                saveCache()
            }
        } catch {
            // A refused local write must not be pushed to the server: that is exactly how the
            // two diverge. Say so instead of swallowing it and writing anyway.
            status = "Couldn't save that change."
            return
        }
        WKInterfaceDevice.current().play(.click)
        await pushToggle(row, item: n)
    }

    /// Writes one shopping row through put_user_recipe. The tap is already applied locally, so
    /// a refusal never loses it: the watch says so and the next refresh reconciles.
    /// Re-applies a tap the server refresh just overwrote. A refused local write is reported,
    /// not swallowed: the boundary refusing means local and remote would otherwise diverge.
    private func reapply(_ item: WatchShoppingItem?) {
        guard let item else { return }
        do {
            try writerBoundary.withEffect {
                if let i = shopping.firstIndex(where: { $0.id == item.id }) { shopping[i] = item }
                else { shopping.append(item) }
                saveCache()
            }
        } catch {
            status = "Couldn't save that change."
        }
    }

    private func pushToggle(_ row: WatchRow, item: WatchShoppingItem? = nil) async {
        guard let base, session != nil, let token = await validToken() else { return }
        if generation == nil {
            // Never write at a generation this watch has not seen. Read one first. The refresh
            // publishes the server's rows over `shopping`, so the tap the user just made is
            // re-applied before the write, not after it.
            await refresh()
            guard generation != nil else {
                status = "Couldn't save that change."
                return
            }
            reapply(item)
        }
        guard let generation else { return }
        let epoch = writerBoundary.captureEpoch()
        do {
            _ = try await rpc("put_user_recipe", base: base, body: [
                "p_caller_generation": generation, "p_kind": "shopping", "p_id": row.id,
                "p_data": (try? JSONSerialization.jsonObject(with: JSONEncoder().encode(row.data))) ?? NSNull(),
                "p_updated_at": row.updated_at, "p_deleted": false,
            ], bearer: token)
            status = nil
        } catch let e as RPCError where e.pgCode == "40001" {
            // The account was cleared elsewhere. The phone refuses to push in this state, and so
            // does the watch: a tap that predates the clear must not resurrect a row into the
            // cleared account. Drop the receipt, keep the tap visible locally, and point at the
            // place where the user can actually resolve it.
            receipt = nil
            reapply(item)
            status = "Your account was cleared on another device. Open Ate on your iPhone to fix it."
        } catch {
            status = "Couldn't save that change."
        }
        // Epoch re-check after the network await: a session change mid-flight leaves the
        // optimistic local state suspect - reconcile it to the server instead of keeping it.
        if (try? writerBoundary.validateEpoch(epoch)) == nil { await refresh() }
    }

    fileprivate func apply(_ p: WatchBridgePayload) {
        try? writerBoundary.withEffect {
            if p.signedOut { signOut() }
            if let s = p.session, s != session { setSession(s); Task { await refresh() } }
            if let g = p.generation, g != generation { adopt(generation: g) }
            phoneCook = p.cook
        }
    }
}

extension WatchStore: WCSessionDelegate {
    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
        let ctx = session.receivedApplicationContext
        Task { @MainActor in if let p = WatchBridgePayload.from(ctx) { self.apply(p) } }
    }
    nonisolated func session(_ session: WCSession, didReceiveApplicationContext ctx: [String: Any]) {
        Task { @MainActor in if let p = WatchBridgePayload.from(ctx) { self.apply(p) } }
    }
    nonisolated func session(_ session: WCSession, didReceiveMessage message: [String: Any]) {
        Task { @MainActor in if let p = WatchBridgePayload.from(message) { self.apply(p) } }
    }
}

/// Keeps step timers alive with the screen down (WKExtendedRuntimeSession) and plays a haptic on finish.
@Observable
@MainActor
final class WristTimer: NSObject, WKExtendedRuntimeSessionDelegate {
    var timer: WatchStepTimer? { didSet { WatchTimerStore.save(timer); WidgetCenter.shared.reloadAllTimelines() } }
    var now = Date()
    private var runtime: WKExtendedRuntimeSession?
    private var ticker: Timer?

    override init() { super.init(); timer = WatchTimerStore.load() }

    func start(title: String, step: Int, seconds: Int) {
        timer = .start(title: title, step: step, seconds: seconds)
        beginRuntime(); startTicking()
    }
    func pauseResume() {
        guard var t = timer else { return }
        if t.endDate == nil { t.resume() } else { t.pause() }
        timer = t
    }
    func cancel() { timer = nil; runtime?.invalidate(); runtime = nil; ticker?.invalidate() }

    private func beginRuntime() {
        runtime?.invalidate()
        let s = WKExtendedRuntimeSession(); s.delegate = self; s.start(); runtime = s
    }
    private func startTicking() {
        ticker?.invalidate()
        ticker = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.tick() }
        }
    }
    private func tick() {
        now = Date()
        guard let t = timer, t.isFinished(at: now) else { return }
        let device = WKInterfaceDevice.current()
        device.play(.success)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { device.play(.notification) }
        timer = nil; ticker?.invalidate(); runtime?.invalidate(); runtime = nil
    }

    nonisolated func extendedRuntimeSessionDidStart(_ s: WKExtendedRuntimeSession) {}
    nonisolated func extendedRuntimeSessionWillExpire(_ s: WKExtendedRuntimeSession) {
        Task { @MainActor in WKInterfaceDevice.current().play(.retry) }
    }
    nonisolated func extendedRuntimeSession(_ s: WKExtendedRuntimeSession, didInvalidateWith reason: WKExtendedRuntimeSessionInvalidationReason, error: Error?) {}
}
