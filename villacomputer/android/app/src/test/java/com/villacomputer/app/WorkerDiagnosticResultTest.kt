package com.villacomputer.app

import com.villacomputer.app.data.diagnosticQueueId
import com.villacomputer.app.data.diagnosticReading
import com.villacomputer.app.model.WorkerJob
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
}
