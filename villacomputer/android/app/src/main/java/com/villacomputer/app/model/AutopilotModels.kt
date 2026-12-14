package com.villacomputer.app.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class AuditJob(
    val id: String,
    val kind: String,
    val state: String,
)

@Serializable
data class AuditJobsResponse(val ok: Boolean, val jobs: List<AuditJob>)

@Serializable
data class AuditCreateResponse(val ok: Boolean, val job: AuditJob)

@Serializable
data class OptimizationProposal(
    val rule: String,
    val metric: String,
    @SerialName("measured_value") val measuredValue: Double,
    val threshold: Double,
    val comparison: String,
    val proposal: String,
    val decision: String,
    @SerialName("execution_allowed") val executionAllowed: Boolean,
    @SerialName("reviewer_user_id") val reviewerUserId: Int? = null,
    @SerialName("decided_at") val decidedAt: Long? = null,
)

@Serializable
data class OptimizationReview(
    @SerialName("job_id") val jobId: String,
    @SerialName("report_hash") val reportHash: String,
    @SerialName("measured_at") val measuredAt: Long,
    val mode: String,
    @SerialName("execution_allowed") val executionAllowed: Boolean,
    val proposals: List<OptimizationProposal>,
)

@Serializable
data class OptimizationReviewResponse(val ok: Boolean, val review: OptimizationReview)

@Serializable
data class DispatchHistory(
    val revision: Long,
    val action: String,
    @SerialName("previous_limit") val previousLimit: Int?,
    @SerialName("new_limit") val newLimit: Int?,
    @SerialName("source_job_id") val sourceJobId: String,
    @SerialName("changed_at") val changedAt: Long,
)

@Serializable
data class DispatchPolicy(
    val scope: String,
    val revision: Long,
    val limit: Int?,
    @SerialName("active_leases") val activeLeases: Int,
    @SerialName("rollback_available") val rollbackAvailable: Boolean,
    val history: List<DispatchHistory>,
)

@Serializable
data class DispatchPolicyResponse(val ok: Boolean, val policy: DispatchPolicy)
