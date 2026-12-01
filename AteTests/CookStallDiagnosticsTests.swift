#if DEBUG
import XCTest
@testable import Ate

@MainActor
final class CookStallDiagnosticsTests: XCTestCase {
    func testRowCarriesTheStallMarkers() {
        let row = CookStallDiagnostics.row(kind: "main-actor-heartbeat", offset: 45, elapsed: 90.25, windows: 2, coversLoading: 1)
        XCTAssertTrue(row.contains("kind=main-actor-heartbeat"))
        XCTAssertTrue(row.contains("offset=45.0"))
        XCTAssertTrue(row.contains("elapsed=90.25"))
        XCTAssertTrue(row.contains("drift_ms=45250"))
        XCTAssertTrue(row.contains("windows=2"))
        XCTAssertTrue(row.contains("coversLoading=1"))
    }

    func testBufferIsBoundedAndJoinedInOrder() {
        let buffer = CookStallDiagnosticsBuffer()
        for i in 1...CookStallDiagnosticsBuffer.maxRows + 5 { buffer.append("row-\(i)") }
        XCTAssertEqual(buffer.rows.count, CookStallDiagnosticsBuffer.maxRows)
        XCTAssertEqual(buffer.rows.first, "row-6")
        XCTAssertEqual(buffer.rows.last, "row-\(CookStallDiagnosticsBuffer.maxRows + 5)")
        XCTAssertEqual(buffer.snapshot, buffer.rows.joined(separator: "\n"))
    }
}
#endif
