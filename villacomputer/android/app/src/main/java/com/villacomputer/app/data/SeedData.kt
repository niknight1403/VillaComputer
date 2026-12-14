package com.villacomputer.app.data

import com.villacomputer.app.model.ClusterSummary
import com.villacomputer.app.model.VillaStateResponse

object SeedData {
    fun initialSnapshot(nowSec: Long = System.currentTimeMillis() / 1000L): VillaStateResponse =
        VillaStateResponse(
            ok = true,
            serverTime = nowSec,
            summary = ClusterSummary(),
            nodes = emptyList(),
            jobs = emptyList(),
            logs = emptyList(),
            topologyLinks = emptyList(),
            cascadeProviders = emptyList(),
            routingRules = emptyList(),
            ephemeralRunners = emptyList(),
            tunnels = emptyList(),
            checkpoints = emptyList(),
            evaluations = emptyList(),
            alerts = emptyList(),
        )
}
