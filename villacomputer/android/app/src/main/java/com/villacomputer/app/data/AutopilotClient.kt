package com.villacomputer.app.data

import com.villacomputer.app.model.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.UUID

object AutopilotClient {
    private val json = Json { ignoreUnknownKeys = true }
    private const val JOBS = "/api/v1/jobs"
    private const val POLICY = "$JOBS/optimization-policy"
    private val jobId = Regex("[A-Za-z0-9_-]{1,64}")
    private val hash = Regex("[a-f0-9]{64}")
    private val rules = setOf("cpu_pressure", "memory_pressure", "disk_pressure")

    internal fun reviewRoute(id: String): String {
        require(jobId.matches(id))
        return "$JOBS/$id/optimization-review"
    }

    internal fun reviewBody(rule: String, decision: String, reportHash: String): String {
        require(rule in rules && decision in setOf("approved_for_planning", "rejected") && hash.matches(reportHash))
        return buildJsonObject {
            put("rule", rule)
            put("decision", decision)
            put("report_hash", reportHash)
        }.toString()
    }

    internal fun applyBody(id: String, rule: String, reportHash: String, revision: Long): String {
        require(jobId.matches(id) && rule in setOf("cpu_pressure", "memory_pressure") &&
            hash.matches(reportHash) && revision >= 0)
        return buildJsonObject {
            put("action", "apply")
            put("expected_revision", revision)
            put("job_id", id)
            put("rule", rule)
            put("report_hash", reportHash)
        }.toString()
    }

    internal fun rollbackBody(revision: Long): String {
        require(revision > 0)
        return buildJsonObject {
            put("action", "rollback")
            put("expected_revision", revision)
        }.toString()
    }

    suspend fun jobs(base: String, token: String): List<AuditJob> =
        json.decodeFromString<AuditJobsResponse>(ApiClient.get(base, JOBS, token)).let {
            check(it.ok)
            it.jobs.filter { job -> job.kind == "optimization_audit" && jobId.matches(job.id) }
        }

    suspend fun create(base: String, token: String): AuditJob {
        val id = "audit-" + UUID.randomUUID().toString()
        val body = buildJsonObject {
            put("id", id)
            put("kind", "optimization_audit")
            put("max_attempts", 1)
            put("payload", buildJsonObject {})
        }.toString()
        return json.decodeFromString<AuditCreateResponse>(ApiClient.postJson(base, JOBS, body, token)).let {
            check(it.ok && it.job.id == id && it.job.kind == "optimization_audit")
            it.job
        }
    }

    suspend fun review(base: String, token: String, id: String): OptimizationReview =
        parseReview(ApiClient.get(base, reviewRoute(id), token), id)

    suspend fun decide(base: String, token: String, id: String, rule: String, decision: String, reportHash: String): OptimizationReview =
        parseReview(ApiClient.postJson(base, reviewRoute(id), reviewBody(rule, decision, reportHash), token), id)

    internal fun parseReview(raw: String, id: String): OptimizationReview =
        json.decodeFromString<OptimizationReviewResponse>(raw).let {
            check(it.ok && it.review.jobId == id && hash.matches(it.review.reportHash) &&
                it.review.mode == "planning_only" && !it.review.executionAllowed &&
                it.review.proposals.all { p -> p.rule in rules && !p.executionAllowed })
            it.review
        }

    suspend fun policy(base: String, token: String): DispatchPolicy =
        parsePolicy(ApiClient.get(base, POLICY, token))

    suspend fun apply(base: String, token: String, id: String, rule: String, reportHash: String, revision: Long): DispatchPolicy =
        parsePolicy(ApiClient.postJson(base, POLICY, applyBody(id, rule, reportHash, revision), token))

    suspend fun rollback(base: String, token: String, revision: Long): DispatchPolicy =
        parsePolicy(ApiClient.postJson(base, POLICY, rollbackBody(revision), token))

    internal fun parsePolicy(raw: String): DispatchPolicy =
        json.decodeFromString<DispatchPolicyResponse>(raw).let {
            check(it.ok && it.policy.scope == "global_file_analysis_dispatch" &&
                it.policy.revision >= 0 && (it.policy.limit == null || it.policy.limit == 1) &&
                it.policy.activeLeases >= 0)
            it.policy
        }
}
