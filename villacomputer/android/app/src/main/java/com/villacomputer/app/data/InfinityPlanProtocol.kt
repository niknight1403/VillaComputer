package com.villacomputer.app.data

import kotlinx.serialization.json.*

internal data class InfinityPlanTask(
    val step: Int,
    val jobId: String,
    val role: String,
    val dependsOn: List<Int>,
    val state: String,
    val jobState: String,
    val attempts: Int,
    val resultHash: String?,
)

internal data class InfinityPlan(
    val id: String,
    val project: String,
    val targetWorker: String,
    val paused: Boolean,
    val revision: Long,
    val createdAt: Long,
    val globalIntakePaused: Boolean,
    val tasks: List<InfinityPlanTask>,
    val allTasksSucceeded: Boolean,
)

/** Fixed server-side two-stage audit only. Reject incompatible evidence and unsafe path segments. */
internal object InfinityPlanProtocol {
    const val PLANS = "/api/v1/jobs/infinity-plans"
    const val LIST_BYTES = 131072
    const val DETAIL_BYTES = 16384
    private val idPattern = Regex("[A-Za-z0-9_-]{1,64}")
    private val workerPattern = Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
    private val sha = Regex("[a-f0-9]{64}")
    private val jobStates = setOf("QUEUED", "LEASED", "RUNNING", "SUCCEEDED", "FAILED", "CANCEL_REQUESTED", "CANCELLED")
    private val planFields = setOf("id", "project", "target_worker", "mode", "paused", "revision", "created_at",
        "global_intake_paused", "running_jobs_stopped", "tasks", "all_tasks_succeeded", "release_ready")
    private val taskFields = setOf("step", "job_id", "role", "depends_on", "state", "job_state", "attempts", "result_hash")

    fun validWorker(worker: String): Boolean = workerPattern.matches(worker)
    fun validProject(project: String): Boolean = ToolForgeProtocol.validProject(project)

    fun detailRoute(id: String): String {
        require(idPattern.matches(id))
        return "$PLANS/$id"
    }

    fun createBody(id: String, project: String, targetWorker: String): String {
        require(idPattern.matches(id) && validProject(project) && validWorker(targetWorker))
        return buildJsonObject {
            put("id", id)
            put("project", project)
            put("target_worker", targetWorker)
        }.toString()
    }

    fun pauseBody(paused: Boolean, revision: Long): String = ToolForgeProtocol.policyBody(paused, revision)

    private fun JsonObject.flag(key: String): Boolean = getValue(key).jsonPrimitive.let {
        check(!it.isString)
        it.boolean
    }
    private fun JsonObject.token(key: String): String = getValue(key).jsonPrimitive.let {
        check(it.isString)
        it.content
    }
    private fun JsonPrimitive.integer(min: Long, max: Long): Long {
        check(!isString)
        return long.also { check(it in min..max) }
    }
    private fun envelope(raw: String, field: String, maxBytes: Int): JsonElement {
        require(raw.toByteArray(Charsets.UTF_8).size <= maxBytes)
        val data = Json.parseToJsonElement(raw).jsonObject
        check(data.keys == setOf("ok", field) && data.flag("ok"))
        return data.getValue(field)
    }

    private fun task(data: JsonObject, step: Int, predecessor: InfinityPlanTask?): InfinityPlanTask {
        check(data.keys == taskFields)
        check(data.getValue("step").jsonPrimitive.integer(1, 2).toInt() == step)
        val jobId = data.token("job_id").also { check(idPattern.matches(it)) }
        val role = data.token("role").also { check(it == if (step == 1) "Tool Hunter" else "Quality Supervisor") }
        val deps = data.getValue("depends_on").jsonArray
        check(deps.size == (if (step == 1) 0 else 1))
        val dependsOn = deps.map { it.jsonPrimitive.integer(1, 1).toInt() }
        val jobState = data.token("job_state").also { check(it in jobStates) }
        val state = data.token("state")
        val projected = if (step == 2 && jobState == "QUEUED" && predecessor?.jobState != "SUCCEEDED") {
            if (predecessor?.jobState in setOf("FAILED", "CANCELLED")) "BLOCKED" else "WAITING_DEPENDENCY"
        } else jobState
        check(state == projected)
        // Cancellation of a queued dependent job is valid even if the prerequisite is unfulfilled.
        if (step == 2 && jobState !in setOf("QUEUED", "CANCELLED")) check(predecessor?.jobState == "SUCCEEDED")
        val attempts = data.getValue("attempts").jsonPrimitive.integer(0, 1).toInt()
        if (jobState == "QUEUED") check(attempts == 0)
        if (jobState !in setOf("QUEUED", "CANCELLED")) check(attempts == 1)
        if (step == 2 && attempts == 1) check(predecessor?.jobState == "SUCCEEDED")
        val resultHash = if (data.getValue("result_hash") === JsonNull) null else {
            data.token("result_hash").also { check(sha.matches(it)) }
        }
        check((resultHash != null) == (jobState == "SUCCEEDED"))
        return InfinityPlanTask(step, jobId, role, dependsOn, state, jobState, attempts, resultHash)
    }

    private fun plan(data: JsonObject): InfinityPlan {
        check(data.keys == planFields && data.token("mode") == "fixed_local_audit")
        check(!data.flag("running_jobs_stopped") && !data.flag("release_ready"))
        val id = data.token("id").also { check(idPattern.matches(it)) }
        val project = data.token("project").also { check(validProject(it)) }
        val worker = data.token("target_worker").also { check(validWorker(it)) }
        val rows = data.getValue("tasks").jsonArray
        check(rows.size == 2)
        val first = task(rows[0].jsonObject, 1, null)
        val second = task(rows[1].jsonObject, 2, first)
        check(first.jobId != second.jobId)
        val tasks = listOf(first, second)
        val allTasksSucceeded = data.flag("all_tasks_succeeded")
        check(allTasksSucceeded == tasks.all { it.jobState == "SUCCEEDED" })
        return InfinityPlan(id, project, worker, data.flag("paused"),
            data.getValue("revision").jsonPrimitive.integer(0, Long.MAX_VALUE),
            data.getValue("created_at").jsonPrimitive.integer(0, Long.MAX_VALUE),
            data.flag("global_intake_paused"), tasks, allTasksSucceeded)
    }

    fun parseList(raw: String): List<InfinityPlan> {
        val rows = envelope(raw, "plans", LIST_BYTES).jsonArray
        check(rows.size <= 50)
        return rows.map { plan(it.jsonObject) }.also { plans ->
            check(plans.map { it.id }.distinct().size == plans.size)
            val jobs = plans.flatMap { it.tasks }.map { it.jobId }
            check(jobs.distinct().size == jobs.size)
        }
    }

    fun parseDetail(raw: String, expectedId: String): InfinityPlan {
        require(idPattern.matches(expectedId))
        return plan(envelope(raw, "plan", DETAIL_BYTES).jsonObject).also { check(it.id == expectedId) }
    }

    fun parseCreated(raw: String, id: String, project: String, worker: String): InfinityPlan =
        parseDetail(raw, id).also { check(it.project == project && it.targetWorker == worker) }

    fun parsePause(raw: String, previous: InfinityPlan, paused: Boolean): InfinityPlan =
        parseDetail(raw, previous.id).also {
            check(previous.paused != paused && previous.revision < Long.MAX_VALUE)
            check(it.paused == paused && it.revision == previous.revision + 1)
            check(it.project == previous.project && it.targetWorker == previous.targetWorker && it.createdAt == previous.createdAt)
            check(it.tasks.map { task -> task.jobId } == previous.tasks.map { task -> task.jobId })
        }
}
