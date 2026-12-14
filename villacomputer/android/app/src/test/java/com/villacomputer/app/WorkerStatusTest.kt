package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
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
        assertNull(state.jobs.first().output)
        assertEquals("ok", state.jobs.last().output)
    }
}
