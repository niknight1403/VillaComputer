package com.villacomputer.app

import com.villacomputer.app.data.AutopilotClient
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.Assert.*
import org.junit.Test

class AutopilotClientTest {
    private val hash = "a".repeat(64)

    @Test fun planningAndApplicationAreSeparateRequests() {
        val planning = Json.parseToJsonElement(AutopilotClient.reviewBody("cpu_pressure", "approved_for_planning", hash)).jsonObject
        assertEquals(setOf("rule","decision","report_hash"), planning.keys)
        val apply = Json.parseToJsonElement(AutopilotClient.applyBody("audit-1","cpu_pressure",hash,4)).jsonObject
        assertEquals("apply", apply.getValue("action").jsonPrimitive.content)
        assertEquals(4L, apply.getValue("expected_revision").jsonPrimitive.long)
        assertEquals(hash, apply.getValue("report_hash").jsonPrimitive.content)
    }

    @Test fun invalidActionsAndPathsRejected() {
        assertTrue(runCatching { AutopilotClient.reviewRoute("../bad") }.isFailure)
        assertTrue(runCatching { AutopilotClient.applyBody("audit-1","disk_pressure",hash,0) }.isFailure)
        assertTrue(runCatching { AutopilotClient.reviewBody("cpu_pressure","execute",hash) }.isFailure)
        assertTrue(runCatching { AutopilotClient.rollbackBody(0) }.isFailure)
    }

    @Test fun policyRequiresServerFieldsAndDoesNotInventLimit() {
        val raw = """{"ok":true,"policy":{"scope":"global_file_analysis_dispatch","revision":0,"limit":null,"active_leases":0,"rollback_available":false,"history":[]}}"""
        assertNull(AutopilotClient.parsePolicy(raw).limit)
        assertTrue(runCatching { AutopilotClient.parsePolicy("""{"ok":true,"policy":{}}""") }.isFailure)
        assertTrue(runCatching { AutopilotClient.parsePolicy(raw.replace("null","5")) }.isFailure)
    }

    @Test fun reviewBindsReportToRequestedJob() {
        val raw = """{"ok":true,"review":{"job_id":"audit-1","report_hash":"$hash","measured_at":123,"mode":"planning_only","execution_allowed":false,"proposals":[]}}"""
        assertTrue(AutopilotClient.parseReview(raw,"audit-1").proposals.isEmpty())
        assertTrue(runCatching { AutopilotClient.parseReview(raw,"audit-2") }.isFailure)
        assertTrue(runCatching { AutopilotClient.parseReview(raw.replace("false","true"),"audit-1") }.isFailure)
    }
}
