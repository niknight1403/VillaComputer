package com.villacomputer.app.data

import java.util.UUID

internal object ToolForgeClient {
    suspend fun policy(base: String, token: String): ForgePolicy = ToolForgeProtocol.parsePolicy(
        ApiClient.getBounded(base, ToolForgeProtocol.POLICY, token, ToolForgeProtocol.DETAIL_BYTES))

    suspend fun setPolicy(base: String, token: String, paused: Boolean, revision: Long): ForgePolicy =
        ToolForgeProtocol.parsePolicy(ApiClient.postBounded(base, ToolForgeProtocol.POLICY, token,
            ToolForgeProtocol.policyBody(paused, revision), ToolForgeProtocol.DETAIL_BYTES)).also {
            check(it.paused == paused && it.revision > revision)
        }

    suspend fun jobs(base: String, token: String): List<ForgeJob> = ToolForgeProtocol.parseJobs(
        ApiClient.getBounded(base, ToolForgeProtocol.JOBS, token, ToolForgeProtocol.LIST_BYTES))

    suspend fun create(base: String, token: String, project: String): ForgeJob {
        val id = "forge-" + UUID.randomUUID().toString()
        return ToolForgeProtocol.parseCreated(ApiClient.postBounded(base, ToolForgeProtocol.JOBS, token,
            ToolForgeProtocol.createBody(id, project), ToolForgeProtocol.DETAIL_BYTES), id)
    }

    suspend fun detail(base: String, token: String, id: String): ForgeDetail = ToolForgeProtocol.parseDetail(
        ApiClient.getBounded(base, ToolForgeProtocol.detailRoute(id), token, ToolForgeProtocol.DETAIL_BYTES), id)
}
