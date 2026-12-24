package com.villacomputer.app.data

import kotlinx.serialization.json.*

internal data class ForgeJob(val id: String, val state: String)
internal data class ForgeTool(
    val id: String,
    val required: Boolean,
    val status: String,
    val version: String?,
    val fingerprint: String?,
    val health: String,
    val capabilities: List<String>,
    val installation: String,
)
internal data class ForgeReport(
    val status: String,
    val stacks: List<String>,
    val truncated: Boolean,
    val tools: List<ForgeTool>,
)
internal data class ForgeDetail(val job: ForgeJob, val report: ForgeReport?)
internal data class ForgePolicy(val revision: Long, val paused: Boolean, val updatedAt: Long?)

/** Only known structural report fields are accepted; never render raw payload, error or log text. */
internal object ToolForgeProtocol {
    const val JOBS = "/api/v1/jobs"
    const val KIND = "tool_forge_audit"
    const val POLICY = "$JOBS/infinity-policy"
    const val LIST_BYTES = 262144
    const val DETAIL_BYTES = 65536
    private val idPattern = Regex("[A-Za-z0-9_-]{1,64}")
    private val segment = Regex("[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}")
    private val sha = Regex("[a-f0-9]{64}")
    private val versionPattern = Regex("[0-9]{1,6}(?:\\.[0-9]{1,8}){1,5}(?:[-+._][0-9A-Za-z]{1,16})?")
    private val jobStates = setOf("QUEUED", "LEASED", "RUNNING", "CANCEL_REQUESTED", "CANCELLED", "SUCCEEDED", "FAILED")
    private val toolStates = setOf("READY", "MISSING", "QUARANTINED", "UNVERIFIED", "TIMEOUT", "FAILED")
    private val resultStates = setOf("OK", "OUTSIDE_WORKSPACE", "NOT_A_DIRECTORY", "FAILED")
    private val installStates = setOf("NOT_REQUIRED", "BLOCKED_APPROVAL", "BLOCKED_TRUST", "BLOCKED_VERSION", "UNVERIFIED")
    private val checks = setOf("NOT_RUN", "BUDGET_EXHAUSTED", "VERSION_OK", "VERSION_UNPARSED", "FAILED", "TIMEOUT")
    private val stacks = setOf("node", "pnpm", "npm", "yarn", "bun", "python", "uv", "go", "rust", "php", "gradle", "maven", "android", "docker", "cmake", "ninja", "java", "kotlin")
    private val tools = setOf("git", "python", "node", "npm", "pnpm", "yarn", "bun", "pip", "uv", "java", "kotlin", "php", "composer", "rustc", "cargo", "go", "gradle", "maven", "cmake", "ninja", "adb", "sdkmanager", "ndk-build", "emulator", "docker", "gh", "sqlite", "postgres", "gitleaks", "semgrep", "trivy", "pytest", "playwright", "vitest", "aider", "openhands")
    private val capabilities = setOf("version_control", "python_runtime", "node_runtime", "package_manager", "jvm_runtime", "compiler", "php_runtime", "build_system", "android_tool", "android_sdk", "android_ndk", "android_emulator", "container_runtime", "github_cli", "database_client", "secret_scan", "static_analysis", "dependency_scan", "test_runner", "coding_agent")

    fun validProject(path: String): Boolean = path == "." ||
        (path.length in 1..160 && path.split('/').size <= 8 && path.split('/').all(segment::matches))

    fun detailRoute(id: String): String {
        require(idPattern.matches(id))
        return "$JOBS/$id"
    }

    fun createBody(id: String, project: String): String {
        require(idPattern.matches(id) && id.startsWith("forge-") && validProject(project))
        return buildJsonObject {
            put("id", id)
            put("kind", KIND)
            put("max_attempts", 1)
            put("payload", buildJsonObject { put("project", project) })
        }.toString()
    }

    fun policyBody(paused: Boolean, revision: Long): String {
        require(revision >= 0)
        return buildJsonObject {
            put("paused", paused)
            put("expected_revision", revision)
        }.toString()
    }

    fun parsePolicy(raw: String): ForgePolicy {
        val policy = envelope(raw, DETAIL_BYTES).getValue("policy").jsonObject
        check(policy.string("scope") == "infinity_new_job_intake" && !policy.flag("running_jobs_stopped"))
        fun readLong(key: String): Long = policy.getValue(key).jsonPrimitive.let {
            check(!it.isString)
            it.long.also { value -> check(value >= 0) }
        }
        val updatedAt = if (policy.getValue("updated_at") === JsonNull) null else readLong("updated_at")
        return ForgePolicy(readLong("revision"), policy.flag("paused"), updatedAt)
    }

    private fun envelope(raw: String, maxBytes: Int): JsonObject {
        require(raw.toByteArray(Charsets.UTF_8).size <= maxBytes)
        val value = Json.parseToJsonElement(raw).jsonObject
        check(value.flag("ok"))
        return value
    }

    private fun JsonObject.flag(key: String): Boolean {
        val v = getValue(key).jsonPrimitive
        check(!v.isString)
        return v.boolean
    }
    private fun JsonObject.string(key: String): String = getValue(key).jsonPrimitive.let {
        check(it.isString)
        it.content
    }
    private fun JsonObject.optionalToken(key: String, pattern: Regex): String? {
        if (getValue(key) === JsonNull) return null
        return string(key).also { check(pattern.matches(it)) }
    }
    private fun JsonObject.enumValue(key: String, values: Set<String>): String = string(key).also { check(it in values) }
    private fun JsonObject.tokens(key: String, permitted: Set<String>, max: Int): List<String> {
        val array = getValue(key).jsonArray
        check(array.size <= max)
        return array.map { value ->
            val p = value.jsonPrimitive
            check(p.isString && p.content in permitted)
            p.content
        }.also { check(it.distinct().size == it.size) }
    }
    private fun job(value: JsonObject): ForgeJob {
        check(value.string("kind") == KIND)
        val id = value.string("id")
        check(idPattern.matches(id))
        return ForgeJob(id, value.enumValue("state", jobStates))
    }
    fun parseJobs(raw: String): List<ForgeJob> {
        val items = envelope(raw, LIST_BYTES).getValue("jobs").jsonArray
        check(items.size <= 1000)
        val result = items.mapNotNull {
            val obj = it.jsonObject
            if (obj.string("kind") == KIND) job(obj) else null
        }
        check(result.map { it.id }.distinct().size == result.size)
        return result
    }
    fun parseCreated(raw: String, expectedId: String): ForgeJob = job(envelope(raw, DETAIL_BYTES).getValue("job").jsonObject).also {
        check(it.id == expectedId)
    }
    fun parseDetail(raw: String, expectedId: String): ForgeDetail {
        val data = envelope(raw, DETAIL_BYTES).getValue("job").jsonObject
        val job = job(data)
        check(job.id == expectedId)
        // A result is never trusted for a running, failed, or cancelled job.
        if (job.state != "SUCCEEDED") return ForgeDetail(job, null)
        val report = data.getValue("result").jsonObject
        check(!report.flag("install_performed"))
        val resultStatus = report.enumValue("status", resultStates)
        val rows = report.getValue("tools").jsonArray
        check(rows.size <= tools.size)
        val parsed = rows.map {
            val row = it.jsonObject
            ForgeTool(row.enumValue("id", tools), row.flag("required"), row.enumValue("status", toolStates),
                row.optionalToken("version", versionPattern), row.optionalToken("provenance_sha256", sha),
                row.enumValue("health_check", checks), row.tokens("capabilities", capabilities, capabilities.size),
                row.enumValue("install_status", installStates)).also { tool ->
                    if (tool.status == "READY") check(tool.version != null && tool.fingerprint != null && tool.health == "VERSION_OK" && tool.installation == "NOT_REQUIRED")
                }
        }
        check(parsed.map { it.id }.distinct().size == parsed.size)
        if (resultStatus == "OK") check(parsed.isNotEmpty())
        return ForgeDetail(job, ForgeReport(resultStatus, report.tokens("project_stacks", stacks, stacks.size), report.flag("scan_truncated"), parsed))
    }
}
