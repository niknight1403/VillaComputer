package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.DiagnosticAvailability
import com.villacomputer.app.data.diagnosticAvailability
import com.villacomputer.app.model.WorkerHeartbeat
import com.villacomputer.app.model.VillaStateResponse
import com.villacomputer.app.model.WorkerStatus
import kotlinx.serialization.json.Json
import org.junit.Assert.*
import org.junit.Test

class WorkerStatusTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun intakeSupportsBothStatesAndSendsBooleanValues() {
        for (paused in listOf(true, false)) {
            val node = json.decodeFromString<WorkerHeartbeat>(
                """{"worker":"pc","last_seen":496,"cpu_count":4,"memory_mb":8192,"paused":$paused}"""
            )
            assertEquals(paused, node.paused)
            assertEquals(
                json.parseToJsonElement("""{"worker":"pc","paused":$paused}"""),
                json.parseToJsonElement(ApiClient.intakeBody(node.worker, paused))
            )
        }
    }

    @Test
    fun workerReadingsExpireAtSixtySecondsAndAllowPartialReports() {
        val node = json.decodeFromString<WorkerHeartbeat>(
            """{"worker":"pc","last_seen":500,"cpu_count":4,"memory_mb":8192,"cpu_pct":0,"available_mb":512}"""
        )
        assertEquals("CPU 0 % · 512 MiB RAM verfügbar", node.usageLabel(559))
        assertNull(node.usageLabel(560))
        assertNull(node.usageLabel(499))
        assertEquals("CPU 0 %", node.copy(availableMb = null).usageLabel(500))
        assertEquals("512 MiB RAM verfügbar", node.copy(cpuPct = null).usageLabel(500))
        assertNull(node.copy(cpuPct = 101, availableMb = -1L).usageLabel(500))
    }

    @Test
    fun futureHeartbeatNeverBecomesCurrentWithoutAConfirmedSnapshot() {
        val node = WorkerHeartbeat(worker = "pc", lastSeen = 505, paused = false, cpuPct = 16)
        assertNull(node.usageLabel(506, 500))
        assertEquals("Keine bestätigte letzte Meldung", node.reportAgeLabel(506, 500))
        assertEquals(DiagnosticAvailability.NO_RECENT_HEARTBEAT, diagnosticAvailability(listOf(node), 506, 500))
        assertEquals("CPU 16 %", node.usageLabel(506, 506))
        assertEquals("Letzte Meldung vor 1 s", node.reportAgeLabel(506, 506))
        assertEquals(DiagnosticAvailability.REPORTED_READY, diagnosticAvailability(listOf(node), 506, 506))
    }

    @Test
    fun workerHeadlineAndReadingsExpireOnSameServerClockBoundary() {
        val node = WorkerHeartbeat(worker = "pc", lastSeen = 500, paused = false, cpuPct = 16)
        assertEquals("Letzte Meldung vor 59 s", node.reportAgeLabel(559, 500))
        assertEquals("CPU 16 %", node.usageLabel(559, 500))
        assertEquals(DiagnosticAvailability.REPORTED_READY, diagnosticAvailability(listOf(node), 559, 500))
        assertEquals("Letzte Meldung vor mindestens 1 Min.", node.reportAgeLabel(560, 500))
        assertNull(node.usageLabel(560, 500))
        assertEquals(DiagnosticAvailability.NO_RECENT_HEARTBEAT, diagnosticAvailability(listOf(node), 560, 500))
    }

    @Test
    fun accessRequestsAndInvitationResponsesAreValidated() {
        assertEquals("""{"worker":"pc-1"}""", ApiClient.accessBody("pc-1"))
        assertTrue(runCatching { ApiClient.accessBody("invalid id") }.isFailure)
        val code = "ab09".repeat(16)
        assertEquals(code, ApiClient.invitationCode("""{"ok":true,"code":"$code","expires_in":600}"""))
        assertTrue(runCatching { ApiClient.invitationCode("""{"ok":false,"code":"$code"}""") }.isFailure)
        for (invalid in listOf("", code.dropLast(1), code + "a", code.uppercase(), "x".repeat(64))) {
            assertTrue(runCatching { ApiClient.invitationCode("""{"ok":true,"code":"$invalid"}""") }.isFailure)
        }
    }

    @Test
    fun pendingAndRevokedWorkersHaveNoControlsOrReadings() {
        for (access in listOf("invited", "revoked")) {
            val node = json.decodeFromString<WorkerHeartbeat>("""{"worker":"pc","access":"$access"}""")
            assertFalse(node.acceptsJobs)
            assertNull(node.copy(lastSeen = 500, cpuPct = 75).usageLabel(505))
            assertTrue(node.copy(access = "individual").acceptsJobs)
            assertTrue(node.copy(access = "shared").acceptsJobs)
            assertTrue(node.copy(access = null).acceptsJobs)
        }
    }

    @Test
    fun adminWithoutEmailCanReadState() {
        val state = json.decodeFromString<VillaStateResponse>(
            """{"ok":true,"user":{"id":1,"email":null,"role":"admin"}}"""
        )
        assertEquals("admin", state.user?.role)
    }

    @Test
    fun workerStatusIncludesPendingAndCompletedDiagnostics() {
        val state = json.decodeFromString<WorkerStatus>(
            """{"ok":true,"server_time":500,
                "workers":[{"worker":"pc","last_seen":496,"cpu_count":4,"memory_mb":8192}],
                "jobs":[{"id":2,"kind":"diagnostics","status":"queued","output":null},
                        {"id":1,"kind":"diagnostics","status":"completed","worker":"pc","output":"ok"}]}"""
        )
        assertEquals(8192L, state.workers.single().memoryMb)
        assertNull(state.workers.single().paused)
        assertNull(state.workers.single().usageLabel(state.serverTime))
        assertNull(state.jobs.first().output)
        assertEquals("ok", state.jobs.last().output)
    }
}
