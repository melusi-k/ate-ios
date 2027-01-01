#if DEBUG
import Foundation
import UIKit
import SwiftUI

/// Diagnostics-only sampler for the inherited Cook Mode entry stall (#498
/// follow-up): an app-side main-actor heartbeat plus cover-loading count, kept
/// in a small bounded buffer that is mirrored to plain files from a serial
/// background queue (a host path passed by the UI test, plus a fixed-name
/// app-container file the job's existing retention step collects). The UI test
/// reads its file once at teardown - no accessibility query, no logger work on
/// the main actor in the heartbeat window - and prints the rows into the
/// xcodebuild log, the artifact channel the job already retains, so the rows
/// survive even when unified-log collection fails (run 46283797622,
/// account-cooking: simulator-unified.log came back 339 bytes). Compiled DEBUG
/// only and gated on the one explicit launch argument the cook-completion
/// journey already passes; it starts no work and writes no file otherwise.
enum CookStallDiagnostics {
    @MainActor private(set) static var started = false
    @MainActor static let buffer = CookStallDiagnosticsBuffer()

    /// Two destinations, each independent and each inert on failure. Primary:
    /// the host path from -qaCookStallDiagnosticsPath <path> (UI-test launch
    /// arguments of the form -key value surface through UserDefaults' argument
    /// domain); iOS Simulator processes share the host filesystem, and the UI
    /// test reads that file once at teardown. Fallback: a fixed-name file in the
    /// app container's tmp, which the job's existing retention step pulls out
    /// with `xcrun simctl get_app_container` into the uploaded
    /// cook-completion-window directory. If the host-path write is ever refused,
    /// only that destination goes inert and the fallback still yields rows.
    private static let sink = CookStallDiagnosticsFileSink(paths: {
        var paths: [String] = []
        if let hostPath = UserDefaults.standard.string(forKey: "qaCookStallDiagnosticsPath"),
           !hostPath.isEmpty {
            paths.append(hostPath)
        }
        paths.append(URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("cook-stall-diag.txt").path)
        return paths
    }())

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
    static func row(kind: String, offset: Double, elapsed: Double, windows: Int, coversLoading: Int,
                    processCPU: Double = -1) -> String {
        let cpu = processCPU < 0 ? -1 : Int((processCPU * 1000).rounded())
        return "cook-stall-diag kind=\(kind) offset=\(offset) elapsed=\(elapsed) drift_ms=\(Int(((elapsed - offset) * 1000).rounded())) windows=\(windows) coversLoading=\(coversLoading) proc_cpu_ms=\(cpu)"
    }

    /// Cumulative CPU seconds burned by this process. Paired with the wall-clock
    /// drift it separates the two readings of a late heartbeat: a main thread that
    /// is busy computing (CPU advances with the gap) from one that is being
    /// descheduled by a contended host (CPU stands still while the gap grows).
    /// Diagnostic only, no allocation, no logging, safe to call on the main actor.
    static func processCPUSeconds() -> Double {
        var usage = rusage()
        guard getrusage(RUSAGE_SELF, &usage) == 0 else { return -1 }
        func seconds(_ value: timeval) -> Double {
            Double(value.tv_sec) + Double(value.tv_usec) / 1_000_000
        }
        return seconds(usage.ru_utime) + seconds(usage.ru_stime)
    }

    @MainActor static func sample(kind: String, offset: Double, startedAt: TimeInterval) -> String {
        let elapsed = ProcessInfo.processInfo.systemUptime - startedAt
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows).prefix(8).count
        return row(kind: kind, offset: offset, elapsed: elapsed, windows: windows,
                   coversLoading: CoverStore.shared.loading.count, processCPU: processCPUSeconds())
    }

    /// The main actor's whole per-sample cost: one in-memory append and one
    /// non-blocking handoff. Every byte of file work runs on the sink's serial
    /// background queue, and nothing here logs.
    @MainActor static func emit(_ row: String) {
        buffer.append(row)
        sink.append(row)
    }
}

/// Serial background appender for the diagnostics files. The main actor only
/// enqueues row strings; files are created lazily and appended here, so a slow
/// disk can never stall the heartbeat being observed. Every destination is
/// independently inert on failure: the throwing write(contentsOf:) sits inside
/// a catch that disables that destination for the rest of the run - no crash,
/// no log, no retry. The buffer is bounded (a fixed 15 rows per sampler run),
/// so the queue is bounded too.
final class CookStallDiagnosticsFileSink: @unchecked Sendable {
    private let queue = DispatchQueue(label: "ate.qa.cook-stall-diagnostics.file-sink")
    private let paths: [String]
    private var handles: [String: FileHandle] = [:]
    private var disabledPaths: Set<String> = []

    init(paths: [String]) { self.paths = paths }

    func append(_ row: String) {
        queue.async {
            guard let data = (row + "\n").data(using: .utf8) else { return }
            for path in self.paths where !self.disabledPaths.contains(path) {
                do {
                    if self.handles[path] == nil {
                        FileManager.default.createFile(atPath: path, contents: nil)
                        self.handles[path] = try FileHandle(forWritingTo: URL(fileURLWithPath: path))
                    }
                    try self.handles[path]?.write(contentsOf: data)
                } catch {
                    self.disabledPaths.insert(path)
                }
            }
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
