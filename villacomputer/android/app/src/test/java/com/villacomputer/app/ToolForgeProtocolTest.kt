package com.villacomputer.app

import com.villacomputer.app.data.ToolForgeProtocol
import com.villacomputer.app.data.readBoundedJson
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class ToolForgeProtocolTest {
    private val id = "forge-123"
    private val hash = "a".repeat(64)
    private fun response(result: String, state: String = "SUCCEEDED", jobId: String = id) =
        """{"ok":true,"job":{"id":"$jobId","kind":"tool_forge_audit","state":"$state","result":$result}}"""
    private val report = """{"status":"OK","project_stacks":["node"],"scan_truncated":false,"install_performed":false,"tools":[{"id":"git","required":true,"status":"READY","version":"2.48.1","provenance_sha256":"$hash","health_check":"VERSION_OK","capabilities":["version_control"],"install_status":"NOT_REQUIRED"}]}"""

    @Test fun createUsesOneAttemptAndOnlySafeProjectArgument() {
        val body = Json.parseToJsonElement(ToolForgeProtocol.createBody(id, "workspace/app-01")).jsonObject
        assertEquals(setOf("id", "kind", "max_attempts", "payload"), body.keys)
        assertEquals(id, body.getValue("id").jsonPrimitive.content)
        assertEquals("tool_forge_audit", body.getValue("kind").jsonPrimitive.content)
        assertEquals(1, body.getValue("max_attempts").jsonPrimitive.int)
        assertEquals(setOf("project"), body.getValue("payload").jsonObject.keys)
        assertTrue(ToolForgeProtocol.validProject("."))
        for (invalid in listOf("../private", "foo/../secret", "/etc", "foo\\bar", "https://site.test", "a//b", "", "x\u0000y")) {
            assertFalse(invalid, ToolForgeProtocol.validProject(invalid))
            assertTrue(runCatching { ToolForgeProtocol.createBody(id, invalid) }.isFailure)
        }
        assertTrue(runCatching { ToolForgeProtocol.detailRoute("../bad") }.isFailure)
    }

    @Test fun listsRealForgeJobsOnlyAndBindsCreateId() {
        val forge = """{"id":"$id","kind":"tool_forge_audit","state":"QUEUED"}"""
        val other = """{"id":"other","kind":"other_job","state":"SUCCEEDED"}"""
        val jobs = ToolForgeProtocol.parseJobs("""{"ok":true,"jobs":[$forge,$other]}""")
        assertEquals(1, jobs.size)
        assertEquals("QUEUED", jobs.single().state)
        assertEquals(id, ToolForgeProtocol.parseCreated("""{"ok":true,"job":$forge}""", id).id)
        assertTrue(runCatching { ToolForgeProtocol.parseCreated("""{"ok":true,"job":$forge}""","forge-2") }.isFailure)
    }

    @Test fun completionRequiresValidWorkerReport() {
        val detail = ToolForgeProtocol.parseDetail(response(report), id)
        assertEquals("OK", detail.report!!.status)
        assertEquals("2.48.1", detail.report!!.tools.single().version)
        assertEquals(hash, detail.report!!.tools.single().fingerprint)
        assertNull(ToolForgeProtocol.parseDetail(response(report, "RUNNING"), id).report)
        assertNull(ToolForgeProtocol.parseDetail(response("null", "FAILED"), id).report)
        assertTrue(runCatching { ToolForgeProtocol.parseDetail(response("null"), id) }.isFailure)
        assertTrue(runCatching { ToolForgeProtocol.parseDetail(response(report), "forge-other") }.isFailure)
    }

    @Test fun refusesUnverifiedOrUnboundedWorkerFields() {
        for (invalid in listOf(
            report.replace("\"install_performed\":false", "\"install_performed\":true"),
            report.replace(hash,"/private/key"),
            report.replace("2.48.1","NO_TOKEN"),
            report.replace("\"READY\"","\"FAKE_GREEN\""),
            report.replace("\"VERSION_OK\"","\"NOT_RUN\""),
            report.replace("\"git\"","\"unknown_tool\""),
            report.replace("\"required\":true","\"required\":\"true\""),
            report + " ".repeat(ToolForgeProtocol.DETAIL_BYTES),
        )) assertTrue(runCatching { ToolForgeProtocol.parseDetail(response(invalid), id) }.isFailure)
    }

    @Test fun intakePolicyIsRevisionBoundAndDoesNotClaimProcessStop() {
        val raw = """{"ok":true,"policy":{"scope":"infinity_new_job_intake","revision":4,"paused":true,"updated_at":1730000000,"running_jobs_stopped":false}}"""
        val policy = ToolForgeProtocol.parsePolicy(raw)
        assertTrue(policy.paused)
        assertEquals(4L, policy.revision)
        val request = Json.parseToJsonElement(ToolForgeProtocol.policyBody(false, policy.revision)).jsonObject
        assertEquals(setOf("paused", "expected_revision"), request.keys)
        assertFalse(request.getValue("paused").jsonPrimitive.boolean)
        assertEquals(4L, request.getValue("expected_revision").jsonPrimitive.long)
        for (invalid in listOf(raw.replace("running_jobs_stopped\":false", "running_jobs_stopped\":true"), raw.replace("infinity_new_job_intake", "wrong"), raw.replace("\"revision\":4", "\"revision\":-1"))) {
            assertTrue(runCatching { ToolForgeProtocol.parsePolicy(invalid) }.isFailure)
        }
        assertTrue(runCatching { ToolForgeProtocol.policyBody(false, -1) }.isFailure)
        assertFalse(ToolForgeProtocol.validProject("x".repeat(65)))
        assertFalse(ToolForgeProtocol.validProject(List(9) { "x" }.joinToString("/")))
        assertFalse(ToolForgeProtocol.validProject(List(3) { "x".repeat(54) }.joinToString("/")))
    }

    @Test fun boundedTransportRejectsOversizeAndRemoteErrorText() {
        fun http(code: Int, text: String): Response = Response.Builder()
            .request(Request.Builder().url("https://example.invalid/").build())
            .code(code).protocol(Protocol.HTTP_1_1).message("fixture")
            .body(text.toResponseBody()).build()
        http(200, "{} ").use { assertEquals("{} ", readBoundedJson(it, 3)) }
        http(200, "x".repeat(9)).use {
            assertTrue(runCatching { readBoundedJson(it, 8) }.isFailure)
        }
        http(401, "FAKE_SECRET_DO_NOT_DISPLAY").use {
            val error = runCatching { readBoundedJson(it, 64) }.exceptionOrNull()!!
            assertFalse(error.message.orEmpty().contains("FAKE_SECRET"))
        }
    }

    @Test fun missingToolAndPartialScanRemainVisible() {
        val missing = report.replace("\"READY\"","\"MISSING\"")
            .replace("\"2.48.1\"","null").replace("\"$hash\"","null")
            .replace("\"VERSION_OK\"","\"NOT_RUN\"")
            .replace("\"NOT_REQUIRED\"","\"BLOCKED_APPROVAL\"")
            .replace("\"scan_truncated\":false","\"scan_truncated\":true")
        val parsed = ToolForgeProtocol.parseDetail(response(missing), id).report!!
        assertTrue(parsed.truncated)
        assertEquals("MISSING", parsed.tools.single().status)
        assertNull(parsed.tools.single().version)
        assertEquals("BLOCKED_APPROVAL", parsed.tools.single().installation)
    }
}
