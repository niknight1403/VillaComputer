package com.villacomputer.app

import com.villacomputer.app.data.InfinityPlanProtocol
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class InfinityPlanProtocolTest {
    private val hash = "a".repeat(64)

    private fun task(
        step: Int, jobState: String, state: String = jobState,
        attempts: Int = if (jobState == "QUEUED") 0 else 1,
        evidence: String = if (jobState == "SUCCEEDED") "\"$hash\"" else "null",
        jobId: String = "step-$step",
    ): String = """{"step":$step,"job_id":"$jobId","role":"${if (step == 1) "Tool Hunter" else "Quality Supervisor"}","depends_on":${if (step == 1) "[]" else "[1]"},"state":"$state","job_state":"$jobState","attempts":$attempts,"result_hash":$evidence}"""

    private fun plan(
        first: String = task(1, "QUEUED"), second: String = task(2, "QUEUED", "WAITING_DEPENDENCY"),
        id: String = "audit-01", revision: Int = 0, paused: Boolean = false, succeeded: Boolean = false,
    ): String = """{"id":"$id","project":".","target_worker":"worker-a","mode":"fixed_local_audit","paused":$paused,"revision":$revision,"created_at":1730000000,"global_intake_paused":false,"running_jobs_stopped":false,"tasks":[$first,$second],"all_tasks_succeeded":$succeeded,"release_ready":false}"""

    private fun detail(value: String = plan()) = """{"ok":true,"plan":$value}"""
    private fun parse(value: String = plan()) = InfinityPlanProtocol.parseDetail(detail(value), "audit-01")

    @Test fun createAndRevisionRequestsOnlyPermitExpectedFields() {
        val body = Json.parseToJsonElement(InfinityPlanProtocol.createBody("audit-01", ".", "worker-a")).jsonObject
        assertEquals(setOf("id", "project", "target_worker"), body.keys)
        assertEquals("worker-a", body.getValue("target_worker").jsonPrimitive.content)
        assertEquals("/api/v1/jobs/infinity-plans/audit-01", InfinityPlanProtocol.detailRoute("audit-01"))
        val pause = Json.parseToJsonElement(InfinityPlanProtocol.pauseBody(true, 3)).jsonObject
        assertEquals(setOf("paused", "expected_revision"), pause.keys)
        assertEquals(3L, pause.getValue("expected_revision").jsonPrimitive.long)
        assertTrue(pause.getValue("paused").jsonPrimitive.boolean)
        for (invalid in listOf("", "../bad", "https://x", "_worker", "a".repeat(65))) {
            assertFalse(InfinityPlanProtocol.validWorker(invalid))
            assertTrue(runCatching { InfinityPlanProtocol.createBody("audit-01", ".", invalid) }.isFailure)
        }
        assertTrue(runCatching { InfinityPlanProtocol.createBody("audit-01", "../private", "worker-a") }.isFailure)
        assertTrue(runCatching { InfinityPlanProtocol.detailRoute("../private") }.isFailure)
        assertTrue(runCatching { InfinityPlanProtocol.pauseBody(true, -1) }.isFailure)
    }

    @Test fun realStateProjectionAndEvidenceArePreservedWithoutClaimingRelease() {
        assertEquals("WAITING_DEPENDENCY", parse().tasks[1].state)
        val blocked = parse(plan(task(1, "FAILED"), task(2, "QUEUED", "BLOCKED")))
        assertEquals("BLOCKED", blocked.tasks[1].state)
        assertFalse(blocked.allTasksSucceeded)
        assertEquals("CANCELLED", parse(plan(task(1, "QUEUED"), task(2, "CANCELLED", attempts = 0))).tasks[1].state)
        val completed = parse(plan(task(1, "SUCCEEDED"), task(2, "SUCCEEDED"), succeeded = true))
        assertTrue(completed.allTasksSucceeded)
        assertEquals(hash, completed.tasks[1].resultHash)
    }

    @Test fun rejectsImpossibleDependencyOrFabricatedEvidence() {
        for (invalid in listOf(
            plan(task(1, "QUEUED"), task(2, "RUNNING")),
            plan(task(1, "FAILED"), task(2, "QUEUED", "WAITING_DEPENDENCY")),
            plan(task(1, "SUCCEEDED", evidence = "null"), task(2, "QUEUED")),
            plan(task(1, "QUEUED"), task(2, "QUEUED", "WAITING_DEPENDENCY", evidence = "\"$hash\"")),
            plan(task(1, "QUEUED", attempts = 1)),
            plan(task(1, "SUCCEEDED"), task(2, "SUCCEEDED"), succeeded = false),
            plan().replace("\"release_ready\":false", "\"release_ready\":true"),
            plan().replace("\"running_jobs_stopped\":false", "\"running_jobs_stopped\":true"),
            plan().replace("\"depends_on\":[1]", "\"depends_on\":[]"),
            plan().replace("\"Quality Supervisor\"", "\"Arbitrary Agent\""),
            plan().replace("\"revision\":0", "\"revision\":\"0\""),
            plan() + " ".repeat(InfinityPlanProtocol.DETAIL_BYTES),
        )) assertTrue("Should reject: ${invalid.take(160)}", runCatching { parse(invalid) }.isFailure)
    }

    @Test fun listAndMutationsBindIdentityProjectWorkerAndRevision() {
        val first = plan()
        val second = plan(task(1, "QUEUED", jobId = "other-1"), task(2, "QUEUED", "WAITING_DEPENDENCY", jobId = "other-2"), id = "audit-02")
        val list = """{"ok":true,"plans":[$first,$second]}"""
        assertEquals(2, InfinityPlanProtocol.parseList(list).size)
        assertTrue(runCatching { InfinityPlanProtocol.parseList("""{"ok":true,"plans":[$first,$first]}""") }.isFailure)
        assertTrue(runCatching { InfinityPlanProtocol.parseList("""{"ok":true,"plans":[$first,${plan(id = "audit-02")}]}""") }.isFailure)
        assertEquals("worker-a", InfinityPlanProtocol.parseCreated(detail(), "audit-01", ".", "worker-a").targetWorker)
        assertTrue(runCatching { InfinityPlanProtocol.parseCreated(detail(), "audit-01", ".", "worker-b") }.isFailure)
        assertTrue(runCatching { InfinityPlanProtocol.parseDetail(detail(), "other") }.isFailure)
        val original = parse()
        assertTrue(InfinityPlanProtocol.parsePause(detail(plan(revision = 1, paused = true)), original, true).paused)
        assertTrue(runCatching { InfinityPlanProtocol.parsePause(detail(plan(revision = 2, paused = true)), original, true) }.isFailure)
        assertTrue(runCatching { InfinityPlanProtocol.parsePause(detail(plan(revision = 1, paused = true).replace("step-1", "other-1")), original, true) }.isFailure)
    }
}
