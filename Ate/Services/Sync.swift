import Foundation

/// One row in public.user_recipes (kind = "recipe" | "shopping").
/// Encoding rules (PostgREST is strict): `updated_at` is an integer (bigint column; `123.4` or `123.0` → 22P02),
/// and every object has the same keys (`data` is written as `null`, never omitted → otherwise PGRST102).
struct SyncRecord: Codable, Equatable {
    var user_id: String
    var kind: String            // "recipe" | "shopping"
    var id: String
    var data: AnyJSON?
    var updated_at: Int64       // ms since epoch (bigint column), last-write-wins clock
    var deleted: Bool

    init(user_id: String, kind: String, id: String, data: AnyJSON?, updated_at: Int64, deleted: Bool) {
        self.user_id = user_id; self.kind = kind; self.id = id; self.data = data; self.updated_at = updated_at; self.deleted = deleted
    }
    init(user_id: String, kind: String, id: String, data: AnyJSON?, stampMs: Double, deleted: Bool) {
        self.init(user_id: user_id, kind: kind, id: id, data: data, updated_at: Int64(stampMs.rounded()), deleted: deleted)
    }

    enum CodingKeys: String, CodingKey { case user_id, kind, id, data, updated_at, deleted }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        user_id = try c.decode(String.self, forKey: .user_id)
        kind = try c.decode(String.self, forKey: .kind)
        id = try c.decode(String.self, forKey: .id)
        data = try c.decodeIfPresent(AnyJSON.self, forKey: .data)
        if let i = try? c.decode(Int64.self, forKey: .updated_at) { updated_at = i }
        else if let d = try? c.decode(Double.self, forKey: .updated_at) { updated_at = Int64(d.rounded()) }
        else if let s = try? c.decode(String.self, forKey: .updated_at), let i = Int64(s) { updated_at = i }
        else { updated_at = 0 }
        deleted = (try? c.decode(Bool.self, forKey: .deleted)) ?? false
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(user_id, forKey: .user_id)
        try c.encode(kind, forKey: .kind)
        try c.encode(id, forKey: .id)
        if let data { try c.encode(data, forKey: .data) } else { try c.encodeNil(forKey: .data) }
        try c.encode(updated_at, forKey: .updated_at)
        try c.encode(deleted, forKey: .deleted)
    }
}

/// Opaque JSON value so we can round-trip `data jsonb` without re-modelling it.
struct AnyJSON: Codable, Equatable {
    let raw: Data
    init(_ raw: Data) { self.raw = raw }
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        let v = try c.decode(JSONValue.self)
        raw = try JSONEncoder().encode(v)
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        try c.encode(try JSONDecoder().decode(JSONValue.self, from: raw))
    }
}

indirect enum JSONValue: Codable, Equatable {
    case null, bool(Bool), number(Double), string(String), array([JSONValue]), object([String: JSONValue])
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let b): try c.encode(b)
        case .number(let n): try c.encode(n)
        case .string(let s): try c.encode(s)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        }
    }
}

/// Owner-scoped consistent read: the generation and the rows it fences, taken from one
/// server-side lock. Never assemble this from a separate generation GET plus a rows GET.
struct SyncSnapshot: Equatable {
    var generation: Int64
    var rows: [SyncRecord]
}

enum SyncError: LocalizedError, Equatable {
    case tableMissing, unauthorized
    /// The account's data generation moved on the server (40001). The caller's rows are
    /// stale and must be re-read before anything else is written. Never retried at the
    /// same generation: that write is guaranteed to fail again.
    case staleGeneration
    /// 42501 or PGRST202: the server refused this write path, or does not have it at all.
    /// That is a contract/version mismatch, not a session problem. Reporting it as
    /// "sign in again" would send the user to fix the wrong thing.
    case contractMismatch(String?)
    case http(Int, String?)

    var errorDescription: String? {
        switch self {
        case .tableMissing: return "Cloud sync isn't set up on the server yet (user_recipes table missing)."
        case .unauthorized: return "Your session expired. Sign in again."
        case .staleGeneration: return "Your account data was cleared on another device. Latest pulled."
        case .contractMismatch(let d): return "Ate needs an update before it can sync" + (d.map { " (\($0))" } ?? "") + "."
        case .http(let c, let detail): return "HTTP \(c)" + (detail.map { " — \($0)" } ?? "")
        }
    }
}

protocol SyncService {
    /// Generation and rows together, from one lock.
    func snapshot(session: AuthSession) async throws -> SyncSnapshot
    /// The only client write path. `generation` is the caller's view of the account's data
    /// generation; the server rejects a stale caller instead of silently inheriting.
    func push(_ records: [SyncRecord], generation: Int64, session: AuthSession) async throws
}

final class SupabaseSync: SyncService {
    let baseURL: URL
    let key: String
    init(baseURL: URL, key: String) { self.baseURL = baseURL; self.key = key }

    private func request(_ path: String, method: String, session: AuthSession, body: Data? = nil) -> URLRequest {
        var r = URLRequest(url: baseURL.appendingPathComponent(path))
        r.httpMethod = method
        r.timeoutInterval = 20
        Net.authorize(&r, key: key, bearer: session.accessToken)
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = body
        return r
    }

    private func check(_ data: Data, _ resp: URLResponse) throws {
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if (200..<300).contains(code) { return }
        let text = String(decoding: data, as: UTF8.self)
        let j = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        let pgCode = j?["code"] as? String
        let detail = [pgCode, j?["message"] as? String].compactMap { $0 }.joined(separator: ": ")
        if code == 404 || text.contains("PGRST205") || text.contains("42P01") { throw SyncError.tableMissing }
        // A stale generation is a state, not a failure to retry blind.
        if pgCode == "40001" { throw SyncError.staleGeneration }
        // 42501 (insufficient_privilege) and PGRST202 (no such function) mean the server
        // does not accept this write path. Distinct from an expired session on purpose.
        if pgCode == "42501" || code == 403 || text.contains("PGRST202") {
            throw SyncError.contractMismatch(detail.isEmpty ? nil : String(detail.prefix(160)))
        }
        if code == 401 { throw SyncError.unauthorized }
        throw SyncError.http(code, detail.isEmpty ? nil : String(detail.prefix(160)))
    }

    /// account_data_snapshot() returns {"generation": n, "rows": [...]} from one lock, so the
    /// rows we merge are exactly the rows that generation fences.
    func snapshot(session: AuthSession) async throws -> SyncSnapshot {
        let r = request("rest/v1/rpc/account_data_snapshot", method: "POST", session: session, body: Data("{}".utf8))
        let (data, resp) = try await Net.data(for: r)
        try check(data, resp)
        struct SnapshotDTO: Decodable { let generation: Int64; let rows: [SyncRecord] }
        guard let dto = try? JSONDecoder().decode(SnapshotDTO.self, from: data), dto.generation >= 0 else {
            throw SyncError.http(200, "unreadable account snapshot")
        }
        return SyncSnapshot(generation: dto.generation, rows: dto.rows)
    }

    /// put_user_recipe(p_caller_generation, p_kind, p_id, p_data, p_updated_at, p_deleted).
    /// One call per row, in order: the server's contract is per-row, and a tombstone is just
    /// a row with deleted = true and data = null. The first refusal stops the push, so a
    /// stale generation cannot half-write a library.
    func push(_ records: [SyncRecord], generation: Int64, session: AuthSession) async throws {
        guard !records.isEmpty else { return }
        for rec in records {
            var body: [String: Any] = [
                "p_caller_generation": generation,
                "p_kind": rec.kind,
                "p_id": rec.id,
                "p_updated_at": rec.updated_at,
                "p_deleted": rec.deleted,
            ]
            if let d = rec.data {
                // An unparseable payload is refused before sending, never rewritten to null.
                guard let parsed = try? JSONSerialization.jsonObject(with: d.raw) else {
                    throw SyncError.http(422, "payload for \(rec.kind)/\(rec.id) is not valid JSON; not sent")
                }
                body["p_data"] = parsed
            } else {
                body["p_data"] = NSNull()
            }
            let encoded = try JSONSerialization.data(withJSONObject: body)
            let r = request("rest/v1/rpc/put_user_recipe", method: "POST", session: session, body: encoded)
            let (data, resp) = try await Net.data(for: r)
            try check(data, resp)
        }
    }
}

/// In-memory server for UI tests.
final class MockSync: SyncService {
    private var rows: [String: SyncRecord] = [:]
    /// With `-qaPersistServer` the "server" is a file that survives relaunches (second-device / second-launch pull).
    private static var file: URL { FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appendingPathComponent("qa-mock-server.json") }
    var pushCount = 0
    init() {
        if AppConfig.qaPersistServer, let d = try? Data(contentsOf: Self.file),
           let r = try? JSONDecoder().decode([String: SyncRecord].self, from: d) { rows = r }
        if ProcessInfo.processInfo.arguments.contains("-qaResetServer") { try? FileManager.default.removeItem(at: Self.file); rows = [:] }
    }
    private var down: Bool { ProcessInfo.processInfo.arguments.contains("-qaBackendDown") }
    func snapshot(session: AuthSession) async throws -> SyncSnapshot {
        if down { throw SyncError.http(503, "Service unavailable") }
        // Per-user like the real table (RLS + user_id filter); a shared bag leaked account A into B (test30).
        return SyncSnapshot(generation: mockGeneration, rows: rows.values.filter { $0.user_id == session.userID })
    }
    /// The mock accepts any generation: the RPC's fencing is server behaviour, covered by
    /// the backend e2e, not by the in-memory UI server.
    var mockGeneration: Int64 = 0
    func push(_ records: [SyncRecord], generation: Int64, session: AuthSession) async throws {
        if down { throw SyncError.http(503, "Service unavailable") }
        mockGeneration = generation
        pushCount += 1
        for r in records { rows["\(r.user_id)/\(r.kind)/\(r.id)"] = r }
        if AppConfig.qaPersistServer { try? JSONEncoder().encode(rows).write(to: Self.file) }
    }
}

/// Pure last-write-wins merge, unit-testable.
enum SyncMerge {
    /// Account-switch safety: signing in as a different user than the one this device last synced with
    /// must not merge (or push tombstones of) the previous account's library into the new one.
    static func isAccountSwitch(lastSyncedUser: String?, newUser: String) -> Bool {
        guard let lastSyncedUser else { return false }
        return lastSyncedUser != newUser
    }

    struct Local { var data: [String: Data]; var stamps: [String: Double]; var tombstones: [String: Double] }
    struct Result { var data: [String: Data]; var stamps: [String: Double]; var tombstones: [String: Double]; var push: [String] ; var pushDeletes: [String] }

    static func merge(local: Local, remote: [SyncRecord]) -> Result {
        var data = local.data, stamps = local.stamps, tomb = local.tombstones
        var remoteStamp: [String: Double] = [:]
        for r in remote {
            remoteStamp[r.id] = Double(r.updated_at)
            // Stamps travel as whole ms (bigint); compare rounded so a re-sync is a no-op.
            let localStamp = max(stamps[r.id] ?? -1, tomb[r.id] ?? -1).rounded()
            // Shopping's server row is authoritative on an equal millisecond.
            // This converges clients rather than each keeping a different local
            // payload forever. Recipe conflict semantics remain unchanged.
            let serverWinsShoppingTie = r.kind == "shopping" && Double(r.updated_at) == localStamp
            guard Double(r.updated_at) > localStamp || serverWinsShoppingTie else { continue }
            if r.deleted {
                data[r.id] = nil; stamps[r.id] = nil; tomb[r.id] = Double(r.updated_at)
            } else if let raw = r.data?.raw {
                data[r.id] = raw; stamps[r.id] = Double(r.updated_at); tomb[r.id] = nil
            }
        }
        let push = data.keys.filter { (stamps[$0] ?? 0).rounded() > (remoteStamp[$0] ?? -1) }
        let pushDeletes = tomb.keys.filter { (tomb[$0] ?? 0).rounded() > (remoteStamp[$0] ?? -1) }
        return Result(data: data, stamps: stamps, tombstones: tomb, push: push.sorted(), pushDeletes: pushDeletes.sorted())
    }
}
