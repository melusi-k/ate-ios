#if DEBUG
import Foundation
import UIKit
import SwiftUI

/// Diagnostics-only sampler for the inherited Cook Mode entry stall (#498
/// follow-up): an app-side main-actor heartbeat plus cover-loading count, kept
/// in a small bounded buffer that is mirrored to a plain file from a serial
/// background queue. The UI test passes the file path as a launch argument and
/// reads the file once at teardown - no accessibility query, no logger work on
/// the main actor in the heartbeat window - and prints the rows into the
/// xcodebuild log, the artifact channel the job already retains, so the rows
/// survive even when unified-log collection fails (run 46283797622,
/// account-cooking: simulator-unified.log came back 339 bytes). Compiled DEBUG
/// only and gated on the one explicit launch argument the cook-completion
/// journey already passes; it starts no work and writes no file otherwise.
enum CookStallDiagnostics {
    @MainActor private(set) static var started = false
    @MainActor static let buffer = CookStallDiagnosticsBuffer()

    /// Present only when the UI test passed -qaCookStallDiagnosticsPath <path>.
    /// UI-test launch arguments of the form -key value surface through
    /// UserDefaults' argument domain. The path is a host path: iOS Simulator
    /// processes share the host filesystem, and if the write ever fails the
    /// drain simply finds no file - the test is never affected.
    private static let sink: CookStallDiagnosticsFileSink? = {
        guard let path = UserDefaults.standard.string(forKey: "qaCookStallDiagnosticsPath"),
              !path.isEmpty else { return nil }
        return CookStallDiagnosticsFileSink(path: path)
    }()

    /// Same sample offsets as AccountJourneyAnimationDiagnostics, so the
    /// retained rows line up with the unified-log sampler when both collect.
    static let sampleOffsets = [0.0, 15, 25, 45, 60, 75, 90, 105, 120, 135, 150, 165, 180]

    @MainActor static func startIfRequested() {
        guard AppConfig.isUITesting,
              ProcessInfo.processInfo.arguments.contains("-qaAccountJourneyAnimationDiagnostic"),
              !started else { return }
        started = true
        let startedAt = ProcessInfo.processInfo.systemUptime
        emit(sample(kind: "begin", offset: 0, startedAt: startedAt))
        Task { @MainActor in
            for offset in sampleOffsets {
                let remaining = offset - (ProcessInfo.processInfo.systemUptime - startedAt)
                if remaining > 0 {
                    do { try await Task.sleep(for: .seconds(remaining)) } catch { return }
                }
                guard !Task.isCancelled else { return }
                emit(sample(kind: "main-actor-heartbeat", offset: offset, startedAt: startedAt))
            }
            emit(sample(kind: "end", offset: sampleOffsets.last ?? 0, startedAt: startedAt))
        }
    }

    /// One bounded row. The drift between the requested offset and the actual
    /// elapsed time is the main-thread stall marker: a heartbeat that lands
    /// late marks a main actor that could not service it - the same condition
    /// the failing run's accessibility snapshots timed out on. Counts and
    /// timings only: no recipe ids, titles, or other content.
    static func row(kind: String, offset: Double, elapsed: Double, windows: Int, coversLoading: Int) -> String {
        "cook-stall-diag kind=\(kind) offset=\(offset) elapsed=\(elapsed) drift_ms=\(Int(((elapsed - offset) * 1000).rounded())) windows=\(windows) coversLoading=\(coversLoading)"
    }

    @MainActor static func sample(kind: String, offset: Double, startedAt: TimeInterval) -> String {
        let elapsed = ProcessInfo.processInfo.systemUptime - startedAt
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows).prefix(8).count
        return row(kind: kind, offset: offset, elapsed: elapsed, windows: windows, coversLoading: CoverStore.shared.loading.count)
    }

    /// The main actor's whole per-sample cost: one in-memory append and one
    /// non-blocking handoff. Every byte of file work runs on the sink's serial
    /// background queue, and nothing here logs.
    @MainActor static func emit(_ row: String) {
        buffer.append(row)
        sink?.append(row)
    }
}

/// Serial background appender for the diagnostics file. The main actor only
/// enqueues row strings; the file is created lazily and appended here, so a
/// slow disk can never stall the heartbeat being observed. The buffer is
/// bounded (a fixed 15 rows per sampler run), so the queue is bounded too.
final class CookStallDiagnosticsFileSink: @unchecked Sendable {
    private let queue = DispatchQueue(label: "ate.qa.cook-stall-diagnostics.file-sink")
    private let path: String
    private var handle: FileHandle?

    init(path: String) { self.path = path }

    func append(_ row: String) {
        queue.async {
            if self.handle == nil {
                FileManager.default.createFile(atPath: self.path, contents: nil)
                self.handle = FileHandle(forWritingAtPath: self.path)
            }
            guard let data = (row + "\n").data(using: .utf8) else { return }
            self.handle?.write(data)
        }
    }
}

/// Bounded buffer: capped so a long test can never grow it. Kept in memory so
/// the rows are inspectable without any file or accessibility dependency.
@MainActor @Observable final class CookStallDiagnosticsBuffer {
    static let maxRows = 40
    private(set) var rows: [String] = []
    var snapshot: String { rows.joined(separator: "\n") }
    func append(_ row: String) {
        rows.append(row)
        if rows.count > Self.maxRows { rows.removeFirst(rows.count - Self.maxRows) }
    }
}
#endif
