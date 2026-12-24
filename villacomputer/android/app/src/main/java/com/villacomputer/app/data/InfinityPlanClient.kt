package com.villacomputer.app.data

import java.util.UUID

/** Uses only the established live admin session; never persists a credential or queues offline mutations. */
internal object InfinityPlanClient {
    suspend fun list(base: String, token: String): List<InfinityPlan> = InfinityPlanProtocol.parseList(
        ApiClient.getBounded(base, InfinityPlanProtocol.PLANS, token, InfinityPlanProtocol.LIST_BYTES))

    suspend fun detail(base: String, token: String, id: String): InfinityPlan = InfinityPlanProtocol.parseDetail(
        ApiClient.getBounded(base, InfinityPlanProtocol.detailRoute(id), token, InfinityPlanProtocol.DETAIL_BYTES), id)

    suspend fun create(base: String, token: String, project: String, worker: String): InfinityPlan {
        val id = "audit-" + UUID.randomUUID().toString()
        return InfinityPlanProtocol.parseCreated(ApiClient.postBounded(base, InfinityPlanProtocol.PLANS, token,
            InfinityPlanProtocol.createBody(id, project, worker), InfinityPlanProtocol.DETAIL_BYTES), id, project, worker)
    }

    suspend fun setPaused(base: String, token: String, plan: InfinityPlan, paused: Boolean): InfinityPlan {
        require(plan.paused != paused && plan.revision < Long.MAX_VALUE)
        return InfinityPlanProtocol.parsePause(ApiClient.postBounded(base, InfinityPlanProtocol.detailRoute(plan.id), token,
            InfinityPlanProtocol.pauseBody(paused, plan.revision), InfinityPlanProtocol.DETAIL_BYTES), plan, paused)
    }
}
