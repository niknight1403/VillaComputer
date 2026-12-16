package com.villacomputer.app

import com.villacomputer.app.data.DiagnosticAvailability
import com.villacomputer.app.data.workerErrorAfterDashboardConnection
import com.villacomputer.app.data.canControlWorkers
import com.villacomputer.app.data.completedDiagnosticHistory
import com.villacomputer.app.data.workerRefreshSnapshot
import com.villacomputer.app.data.diagnosticAvailability
import com.villacomputer.app.data.diagnosticQueueId
import com.villacomputer.app.data.diagnosticQueueMessage
import com.villacomputer.app.data.diagnosticReading
import com.villacomputer.app.model.WorkerHeartbeat
import com.villacomputer.app.model.WorkerJob
import com.villacomputer.app.model.WorkerStatus
import java.io.IOException
import org.junit.Assert.*
import org.junit.Test

class WorkerDiagnosticResultTest {
    private val job = WorkerJob(7, "diagnostics", "completed", "paired")
    private val realShape = """{"cpu_count":4,"memory_mb":8192,"timestamp":1760000000,"platform":"linux","cpu_pct":16,"available_mb":4096}"""

    @Test fun onlyConfirmedQueueReceiptReturnsPositiveJobId() {
        assertEquals(7L, diagnosticQueueId("""{"ok":true,"id":7,"status":"queued"}"""))
        for (invalid in listOf(
            """{"ok":true}""", """{"ok":"true","id":7,"status":"queued"}""",
            """{"ok":true,"id":"7","status":"queued"}""", """{"ok":true,"id":0,"status":"queued"}""",
            """{"ok":true,"id":7,"status":"completed"}""",
        )) assertThrows(IllegalStateException::class.java) { diagnosticQueueId(invalid) }
    }

    @Test fun queueNoticeDoesNotMistakeTransportFailureForAConfirmedRejection() {
        val unknown = "Diagnose nicht bestätigt. Bitte zuerst die Auftragsliste prüfen."
        assertEquals(unknown, diagnosticQueueMessage(Result.failure(IOException("HTTP 503: interne Antwort"))))
        assertEquals(unknown, diagnosticQueueMessage(Result.failure(IllegalStateException("ungültige Antwort"))))
        assertEquals(unknown, diagnosticQueueMessage(Result.success(0L)))
        assertEquals("Diagnose #7 wartet auf einen Rechner.", diagnosticQueueMessage(Result.success(7L)))
    }

    @Test fun validatesMeasuredValuesAndNeverShowsInProgressOutput() {
        val reading = requireNotNull(job.copy(output = realShape).diagnosticReading())
        assertEquals(4L, reading.cpuCount)
        assertEquals(8192L, reading.memoryMb)
        assertEquals(1760000000L, reading.capturedAt)
        assertEquals(16L, requireNotNull(reading.cpuPct))
        assertEquals(4096L, requireNotNull(reading.availableMb))
        for (state in listOf("queued", "running", "unknown")) {
            assertNull(job.copy(status = state, output = realShape).diagnosticReading())
        }
        assertNull(job.copy(kind = "audit", output = realShape).diagnosticReading())
    }

    @Test fun rejectsBrokenRequiredValuesAndOmitsInvalidOptionalValues() {
        for (bad in listOf(
            null, "", "{", "[]", "x".repeat(8193),
            realShape.replace("\"cpu_count\":4", "\"cpu_count\":\"4\""),
            realShape.replace("1760000000", "9999999999999999"),
        )) {
            assertNull(job.copy(output = bad).diagnosticReading())
        }
        val reading = requireNotNull(job.copy(output = realShape.replace("8192", "0").replace("16,", "101,")).diagnosticReading())
        assertEquals(0L, reading.memoryMb)
        assertNull(reading.cpuPct)
        assertNull(reading.availableMb)
    }

    @Test fun distinguishesNoAuthorizedWorkerFromStaleOrFutureHeartbeats() {
        val revoked = WorkerHeartbeat("revoked", lastSeen = 1_000L, access = "revoked", paused = false)
        val invited = WorkerHeartbeat("invited", lastSeen = 1_000L, access = "invited", paused = false)
        assertEquals(DiagnosticAvailability.NO_AUTHORIZED_WORKER, diagnosticAvailability(emptyList(), 1_000L))
        assertEquals(DiagnosticAvailability.NO_AUTHORIZED_WORKER, diagnosticAvailability(listOf(revoked, invited), 1_000L))
        val active = WorkerHeartbeat("worker", lastSeen = 940L, access = "individual", paused = false)
        assertEquals(DiagnosticAvailability.NO_RECENT_HEARTBEAT,
            diagnosticAvailability(listOf(active, active.copy(lastSeen = 1_001L), revoked), 1_000L))
        assertEquals(DiagnosticAvailability.REPORTED_READY,
            diagnosticAvailability(listOf(active.copy(lastSeen = 941L)), 1_000L))
    }

    @Test fun distinguishesPausedAndUnconfirmedFromReportedIntake() {
        val paused = WorkerHeartbeat("paused", lastSeen = 1_000L, access = "shared", paused = true)
        val unknown = WorkerHeartbeat("unknown", lastSeen = 1_000L, access = "individual", paused = null)
        assertEquals(DiagnosticAvailability.PAUSED, diagnosticAvailability(listOf(paused), 1_000L))
        assertEquals(DiagnosticAvailability.UNKNOWN, diagnosticAvailability(listOf(paused, unknown), 1_000L))
        assertEquals(DiagnosticAvailability.REPORTED_READY,
            diagnosticAvailability(listOf(paused, unknown.copy(paused = false)), 1_000L))
    }

    @Test fun failedWorkerRefreshRetainsOnlyPreviouslyConfirmedHistoryAndItsTimestamp() {
        val prior = WorkerStatus(true, 1_000L, emptyList(), listOf(
            job.copy(output = realShape), job.copy(id = 8, status = "running", output = realShape),
            job.copy(id = 9, output = "internal diagnostic text"),
        ))
        val out = workerRefreshSnapshot(prior, 10, Result.failure(IOException("internal endpoint text")), 90)
        assertSame(prior, out.status)
        assertEquals(10L, out.receivedMs)
        assertEquals("Worker-Status konnte nicht aktualisiert werden.", out.error)
        assertEquals(listOf(7L), completedDiagnosticHistory(out.status).map { it.id })

        val next = prior.copy(serverTime = 1_005L, jobs = emptyList())
        val recovered = workerRefreshSnapshot(prior, 10, Result.success(next), 100)
        assertEquals(next, recovered.status)
        assertEquals(100L, recovered.receivedMs)
        assertNull(recovered.error)
    }

    @Test fun deniedOrInvalidWorkerRefreshCannotRetainOldHistory() {
        val prior = WorkerStatus(true, 1_000L, emptyList(), listOf(job.copy(output = realShape)))
        for (error in listOf(IOException("HTTP 401: denied"), IOException("HTTP 403: denied"),
            IllegalArgumentException("malformed worker status"))) {
            val out = workerRefreshSnapshot(prior, 10, Result.failure(error), 90)
            assertNull(out.status)
            assertEquals(0L, out.receivedMs)
            assertTrue(completedDiagnosticHistory(out.status).isEmpty())
            assertNotNull(out.error)
        }
    }
    @Test fun recoveredDashboardDoesNotUnlockActionsBeforeFreshWorkerStatus() {
        val prior = WorkerStatus(true, 1_000L, emptyList(), listOf(job.copy(output = realShape)))
        assertTrue(canControlWorkers("admin", true, false, prior, null))
        assertFalse(canControlWorkers("admin", false, false, prior, null))
        val pending = workerErrorAfterDashboardConnection(false, true, prior, null)
        assertNotNull(pending)
        assertFalse(canControlWorkers("admin", true, false, prior, pending))
        assertEquals(pending, workerErrorAfterDashboardConnection(true, true, prior, pending))
        assertEquals(listOf(7L), completedDiagnosticHistory(prior).map { it.id })

        val next = workerRefreshSnapshot(prior, 10, Result.success(prior.copy(serverTime = 1_005L)), 30)
        assertTrue(canControlWorkers("admin", true, false, next.status, next.error))
        assertFalse(canControlWorkers("admin", true, true, next.status, next.error))
        assertFalse(canControlWorkers("guest", true, false, next.status, next.error))
        assertFalse(canControlWorkers("admin", true, false, null, null))
    }

}
