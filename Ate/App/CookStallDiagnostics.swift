#if DEBUG
import Foundation
import UIKit
import OSLog
import SwiftUI

/// Diagnostics-only sampler for the inherited Cook Mode entry stall (#498
/// follow-up): an app-side main-actor heartbeat plus cover-loading count, kept
/// in a small ring buffer that the UI test drains through the accessibility
/// tree and prints into the xcodebuild log - the artifact channel the job
/// already retains - so the rows survive even when unified-log collection
/// fails (run 46283797622, account-cooking: simulator-unified.log came back
/// 339 bytes). Compiled DEBUG only and gated on the one explicit launch
/// argument the cook-completion journey already passes; it starts no work and
/// exposes no element otherwise.
enum CookStallDiagnostics {
    /// The UI test drains the buffer through this accessibility identifier.
    static let bufferAccessibilityIdentifier = "qaCookStallDiagnosticsBuffer"

    @MainActor private(set) static var started = false
    @MainActor static let buffer = CookStallDiagnosticsBuffer()
    private static let log = Logger(subsystem: "com.melusik.ate", category: "CookStallDiagnostic")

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

    @MainActor static func emit(_ row: String) {
        buffer.append(row)
        log.notice("\(row, privacy: .public)")
    }
}

/// Bounded ring buffer behind the accessibility drain: capped so a long test
/// can never grow it, and readable as one joined snapshot string.
@MainActor @Observable final class CookStallDiagnosticsBuffer {
    static let maxRows = 40
    private(set) var rows: [String] = []
    var snapshot: String { rows.joined(separator: "\n") }
    func append(_ row: String) {
        rows.append(row)
        if rows.count > Self.maxRows { rows.removeFirst(rows.count - Self.maxRows) }
    }
}

/// Hosts the diagnostics buffer in the accessibility tree with no visible or
/// hittable surface: a 1x1 element with transparent glyphs behind the root
/// content. The UI test reads its value once at teardown; nothing queries it
/// live, so it cannot stall the test while the app is busy.
struct CookStallDiagnosticsHost: View {
    var body: some View {
        if AppConfig.isUITesting,
           ProcessInfo.processInfo.arguments.contains("-qaAccountJourneyAnimationDiagnostic") {
            Text(" ")
                .font(.system(size: 1))
                .foregroundStyle(.clear)
                .frame(width: 1, height: 1)
                .clipped()
                .accessibilityElement(children: .ignore)
                .accessibilityIdentifier(CookStallDiagnostics.bufferAccessibilityIdentifier)
                .accessibilityValue(CookStallDiagnostics.buffer.snapshot)
        }
    }
}
#endif
