package com.villacomputer.app.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

@Serializable
data class UserInfo(
    val id: Int = 0,
    val username: String = "",
    @SerialName("display_name") val displayName: String = "",
    val email: String? = null,
    val role: String = "viewer",
)

@Serializable
data class BackendInfo(
    val name: String = "VillaComputer Backend",
    val engine: String = "PHP 8.2 + SQLite3 WAL",
    @SerialName("cluster_id") val clusterId: String = "NOT_CONFIGURED",
)

@Serializable
data class ClusterSummary(
    @SerialName("nodes_total") val nodesTotal: Int = 0,
    @SerialName("nodes_online") val nodesOnline: Int = 0,
    @SerialName("nodes_warning") val nodesWarning: Int = 0,
    @SerialName("nodes_offline") val nodesOffline: Int = 0,
    @SerialName("avg_cpu_pct") val avgCpuPct: Int = 0,
    @SerialName("avg_gpu_pct") val avgGpuPct: Int = 0,
    @SerialName("jobs_running") val jobsRunning: Int = 0,
    @SerialName("jobs_queued") val jobsQueued: Int = 0,
    @SerialName("jobs_failed") val jobsFailed: Int = 0,
    @SerialName("total_cost_eur") val totalCostEur: Double = 0.0,
    @SerialName("open_alerts") val openAlerts: Int = 0,
    @SerialName("active_tunnels") val activeTunnels: Int = 0,
)

@Serializable
data class ComputeNode(
    val id: String,
    val name: String,
    val type: String,
    val role: String,
    val region: String,
    @SerialName("ip_address") val ipAddress: String,
    val status: String,
    @SerialName("cpu_pct") val cpuPct: Int = 0,
    @SerialName("ram_used_gb") val ramUsedGb: Double = 0.0,
    @SerialName("ram_total_gb") val ramTotalGb: Double = 0.0,
    @SerialName("gpu_name") val gpuName: String = "",
    @SerialName("gpu_pct") val gpuPct: Int = 0,
    @SerialName("vram_used_gb") val vramUsedGb: Double = 0.0,
    @SerialName("vram_total_gb") val vramTotalGb: Double = 0.0,
    @SerialName("temp_c") val tempC: Int = 0,
    @SerialName("uptime_label") val uptimeLabel: String = "",
    @SerialName("agent_name") val agentName: String = "",
    @SerialName("agent_status") val agentStatus: String = "AKTIV",
    @SerialName("maintenance_mode") val maintenanceMode: Int = 0,
    @SerialName("last_heartbeat_at") val lastHeartbeatAt: Long = 0L,
)

@Serializable
data class ComputeJob(
    val id: String,
    val title: String,
    @SerialName("job_type") val jobType: String,
    val priority: String,
    val status: String,
    @SerialName("progress_pct") val progressPct: Int = 0,
    @SerialName("node_id") val nodeId: String = "",
    @SerialName("route_label") val routeLabel: String = "",
    @SerialName("cost_eur") val costEur: Double = 0.0,
    @SerialName("checkpoint_id") val checkpointId: String = "",
    @SerialName("detail_note") val detailNote: String = "",
    @SerialName("created_at") val createdAt: Long = 0L,
    @SerialName("updated_at") val updatedAt: Long = 0L,
)

@Serializable
data class LogEntry(
    val id: Long = 0L,
    val level: String = "INFO",
    val source: String = "",
    val message: String = "",
    @SerialName("created_at") val createdAt: Long = 0L,
)

@Serializable
data class TopologyLink(
    val id: String,
    @SerialName("source_id") val sourceId: String,
    @SerialName("target_id") val targetId: String,
    val protocol: String,
    val encryption: String,
    @SerialName("latency_ms") val latencyMs: Int = 0,
    @SerialName("bandwidth_mbps") val bandwidthMbps: Int = 0,
    val status: String = "AKTIV",
)

@Serializable
data class CascadeProvider(
    val id: String,
    val name: String,
    val priority: Int,
    val enabled: Int = 1,
    val status: String,
    @SerialName("latency_ms") val latencyMs: Int = 0,
    @SerialName("quota_used") val quotaUsed: Int = 0,
    @SerialName("quota_limit") val quotaLimit: Int = 1,
    @SerialName("default_model") val defaultModel: String = "",
    @SerialName("cost_per_1m") val costPer1m: Double = 0.0,
    @SerialName("last_checked_at") val lastCheckedAt: Long = 0L,
)

@Serializable
data class RoutingRule(
    val id: String,
    val name: String,
    @SerialName("condition_text") val conditionText: String,
    @SerialName("target_action") val targetAction: String,
    val enabled: Int = 1,
    val priority: Int = 1,
)

@Serializable
data class EphemeralRunner(
    val id: String,
    val platform: String,
    @SerialName("runner_name") val runnerName: String,
    @SerialName("gpu_spec") val gpuSpec: String,
    @SerialName("remaining_minutes") val remainingMinutes: Int = 0,
    @SerialName("handoff_status") val handoffStatus: String = "BEREIT",
    @SerialName("active_job_id") val activeJobId: String = "",
    @SerialName("checkpoint_id") val checkpointId: String = "",
    @SerialName("registered_token") val registeredToken: String = "",
    @SerialName("last_heartbeat_at") val lastHeartbeatAt: Long = 0L,
)

@Serializable
data class TunnelInfo(
    val id: String,
    val name: String,
    val protocol: String,
    val endpoint: String,
    val cipher: String,
    val fingerprint: String,
    @SerialName("latency_ms") val latencyMs: Int = 0,
    @SerialName("rx_gb") val rxGb: Double = 0.0,
    @SerialName("tx_gb") val txGb: Double = 0.0,
    @SerialName("keepalive_sec") val keepaliveSec: Int = 25,
    val status: String = "AKTIV",
    @SerialName("last_handshake_at") val lastHandshakeAt: Long = 0L,
)

@Serializable
data class CheckpointInfo(
    val id: String,
    @SerialName("job_id") val jobId: String,
    @SerialName("model_name") val modelName: String,
    @SerialName("step_label") val stepLabel: String,
    @SerialName("size_gb") val sizeGb: Double = 0.0,
    @SerialName("sha256_short") val sha256Short: String = "",
    @SerialName("storage_location") val storageLocation: String = "",
    @SerialName("handoff_state") val handoffState: String = "",
    @SerialName("target_runner") val targetRunner: String = "",
    @SerialName("created_at") val createdAt: Long = 0L,
)

@Serializable
data class EvaluationInfo(
    val id: String,
    @SerialName("suite_name") val suiteName: String,
    @SerialName("model_name") val modelName: String,
    @SerialName("score_pct") val scorePct: Double = 0.0,
    @SerialName("delta_pct") val deltaPct: Double = 0.0,
    @SerialName("latency_ms") val latencyMs: Int = 0,
    val status: String = "BESTANDEN",
    @SerialName("evaluated_at") val evaluatedAt: Long = 0L,
)

@Serializable
data class AlertItem(
    val id: String,
    val severity: String,
    val title: String,
    val message: String,
    val source: String,
    val acknowledged: Int = 0,
    @SerialName("created_at") val createdAt: Long = 0L,
)

@Serializable
data class VillaStateResponse(
    val ok: Boolean = true,
    @SerialName("server_time") val serverTime: Long = 0L,
    val backend: BackendInfo = BackendInfo(),
    val user: UserInfo? = null,
    val summary: ClusterSummary = ClusterSummary(),
    val nodes: List<ComputeNode> = emptyList(),
    val jobs: List<ComputeJob> = emptyList(),
    val logs: List<LogEntry> = emptyList(),
    @SerialName("topology_links") val topologyLinks: List<TopologyLink> = emptyList(),
    @SerialName("cascade_providers") val cascadeProviders: List<CascadeProvider> = emptyList(),
    @SerialName("routing_rules") val routingRules: List<RoutingRule> = emptyList(),
    @SerialName("ephemeral_runners") val ephemeralRunners: List<EphemeralRunner> = emptyList(),
    val tunnels: List<TunnelInfo> = emptyList(),
    val checkpoints: List<CheckpointInfo> = emptyList(),
    val evaluations: List<EvaluationInfo> = emptyList(),
    val alerts: List<AlertItem> = emptyList(),
)

@Serializable
data class AuthResponse(
    val ok: Boolean = false,
    val token: String? = null,
    val user: UserInfo? = null,
    val error: String? = null,
)

@Serializable
data class HealthResponse(
    val ok: Boolean = false,
    val service: String = "",
    val status: String = "",
    @SerialName("php_version") val phpVersion: String = "",
    @SerialName("sqlite_driver") val sqliteDriver: String = "",
    @SerialName("server_time") val serverTime: Long = 0L,
    @SerialName("schema_version") val schemaVersion: String = "",
    val capabilities: JsonObject? = null,
)

@Serializable
data class MutationResponse(
    val ok: Boolean = false,
    val message: String? = null,
    val error: String? = null,
    @SerialName("selected_provider") val selectedProvider: String? = null,
    val trace: List<String> = emptyList(),
    val token: String? = null,
    val state: VillaStateResponse? = null,
)

@Serializable
data class SyncResponse(
    val ok: Boolean = false,
    @SerialName("applied_ids") val appliedIds: List<String> = emptyList(),
    @SerialName("server_time") val serverTime: Long = 0L,
    val backend: BackendInfo = BackendInfo(),
    val user: UserInfo? = null,
    val summary: ClusterSummary = ClusterSummary(),
    val nodes: List<ComputeNode> = emptyList(),
    val jobs: List<ComputeJob> = emptyList(),
    val logs: List<LogEntry> = emptyList(),
    @SerialName("topology_links") val topologyLinks: List<TopologyLink> = emptyList(),
    @SerialName("cascade_providers") val cascadeProviders: List<CascadeProvider> = emptyList(),
    @SerialName("routing_rules") val routingRules: List<RoutingRule> = emptyList(),
    @SerialName("ephemeral_runners") val ephemeralRunners: List<EphemeralRunner> = emptyList(),
    val tunnels: List<TunnelInfo> = emptyList(),
    val checkpoints: List<CheckpointInfo> = emptyList(),
    val evaluations: List<EvaluationInfo> = emptyList(),
    val alerts: List<AlertItem> = emptyList(),
) {
    fun toVillaState(): VillaStateResponse = VillaStateResponse(
        ok = ok,
        serverTime = serverTime,
        backend = backend,
        user = user,
        summary = summary,
        nodes = nodes,
        jobs = jobs,
        logs = logs,
        topologyLinks = topologyLinks,
        cascadeProviders = cascadeProviders,
        routingRules = routingRules,
        ephemeralRunners = ephemeralRunners,
        tunnels = tunnels,
        checkpoints = checkpoints,
        evaluations = evaluations,
        alerts = alerts,
    )
}

data class SyncQueueItem(
    val id: Long,
    val clientMutationId: String,
    val endpoint: String,
    val payloadJson: String,
    val descriptionDe: String,
    val status: String,
    val retryCount: Int,
    val createdAt: Long,
    val lastError: String,
)

@Serializable
data class AppSettings(
    val darkTheme: Boolean = true,
    val refreshIntervalSeconds: Int = 10,
    val baseUrl: String = "https://villacomputer-api-production.up.railway.app",
    val alertNodeOffline: Boolean = true,
    val alertQuotaFallback: Boolean = true,
    val alertJobError: Boolean = true,
    val alertRunnerExpiry: Boolean = true,
    val deviceId: String = "",
    val deviceName: String = "Android-Konsole",
)

data class LocalDbStats(
    val hasSnapshot: Boolean,
    val lastSyncEpochSec: Long,
    val pendingSyncCount: Int,
    val cachedNodeCount: Int,
    val cachedJobCount: Int,
)

@Serializable
data class WorkerHeartbeat(
    val worker: String,
    @SerialName("last_seen") val lastSeen: Long = 0L,
    @SerialName("cpu_count") val cpuCount: Int = 0,
    @SerialName("memory_mb") val memoryMb: Long = 0L,
    val access: String? = null,
    val paused: Boolean? = null,
    @SerialName("cpu_pct") val cpuPct: Int? = null,
    @SerialName("available_mb") val availableMb: Long? = null,
) {
    val acceptsJobs: Boolean
        get() = access == null || access == "shared" || access == "individual"

    internal fun reportAgeSeconds(nowSec: Long, snapshotSec: Long): Long? =
        if (lastSeen > 0L && lastSeen <= snapshotSec && lastSeen <= nowSec) nowSec - lastSeen else null

    internal fun recentlyReported(nowSec: Long, snapshotSec: Long): Boolean =
        reportAgeSeconds(nowSec, snapshotSec)?.let { it < 60L } == true

    internal fun reportAgeLabel(nowSec: Long, snapshotSec: Long): String {
        val age = reportAgeSeconds(nowSec, snapshotSec) ?: return "Keine bestätigte letzte Meldung"
        return if (age < 60L) "Letzte Meldung vor ${age} s" else "Letzte Meldung vor mindestens 1 Min."
    }

    fun usageLabel(nowSec: Long, snapshotSec: Long = nowSec): String? {
        if (!acceptsJobs || !recentlyReported(nowSec, snapshotSec)) return null
        return listOfNotNull(
            cpuPct?.takeIf { it in 0..100 }?.let { "CPU $it %" },
            availableMb?.takeIf { it in 0L..memoryMb }?.let { "$it MiB RAM verfügbar" },
        ).joinToString(" · ").ifEmpty { null }
    }
}

@Serializable
data class WorkerJob(
    val id: Long,
    val kind: String,
    val status: String,
    val worker: String? = null,
    val output: String? = null,
)

@Serializable
data class WorkerStatus(
    val ok: Boolean,
    @SerialName("server_time") val serverTime: Long,
    val workers: List<WorkerHeartbeat>,
    val jobs: List<WorkerJob>,
)
