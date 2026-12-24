package com.villacomputer.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.backendLogoutMessage
import com.villacomputer.app.data.BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT
import com.villacomputer.app.data.INVALID_BACKEND_ADDRESS
import com.villacomputer.app.data.parseBackendOrigin
import com.villacomputer.app.data.RepoResult
import com.villacomputer.app.data.VillaLocalDatabase
import com.villacomputer.app.data.VillaRepository
import com.villacomputer.app.data.workerRefreshSnapshot
import com.villacomputer.app.data.diagnosticQueueMessage
import com.villacomputer.app.data.workerErrorAfterDashboardConnection
import com.villacomputer.app.data.canControlWorkers
import com.villacomputer.app.model.*
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

enum class PrimaryTab(val label: String) {
    DASHBOARD("Übersicht"),
    NODES("Nodes"),
    JOBS("Jobs"),
    LOGS("Logs"),
    MORE("Mehr"),
}

enum class SubModule(val title: String, val subtitle: String) {
    TOPOLOGY("Infrastruktur-Topologie", "Mesh-Graph · WireGuard & SSH"),
    CASCADE("API-Cascade & Hunter", "OpenRouter, Groq, Cerebras, Gemini, HF"),
    RUNNERS("Ephemeral-Runner", "Colab, Kaggle, Lightning AI, HF ZeroGPU"),
    TUNNELS("Worker & Tunnel", "SSH, WireGuard & mTLS-Verbindungen"),
    CHECKPOINTS("Checkpoints & Eval", "Modell-Snapshots & Benchmark-Status"),
    AUTOPILOT("Autopilot", "Quantum Infinity · Audit & Freigaben"),
    SETTINGS("Einstellungen", "Themes, Intervalle, Auth & Sync-Queue"),
}

data class VillaUiState(
    val state: VillaStateResponse,
    val settings: AppSettings,
    val user: UserInfo? = null,
    val workerStatus: WorkerStatus? = null,
    val workerReceivedMs: Long = 0L,
    val workerError: String? = null,
    val submittingDiagnostics: Boolean = false,
    val updatingWorker: String? = null,
    val isOnline: Boolean = false,
    val isRefreshing: Boolean = false,
    val isSyncingQueue: Boolean = false,
    val lastSyncTimeSec: Long = 0L,
    val pendingSyncItems: List<SyncQueueItem> = emptyList(),
    val dbStats: LocalDbStats = LocalDbStats(false, 0L, 0, 0, 0),
    val bannerMessage: String? = null,
    val backendCheckMessage: String? = null,
    val isCheckingBackend: Boolean = false,
    val isSigningOut: Boolean = false,
    val adminSessionRevision: Long = 0L,
    val cascadeTrace: List<String> = emptyList(),
    val cpuHistory: List<Float> = emptyList(),
    val gpuHistory: List<Float> = emptyList(),
    val latencyHistory: List<Float> = emptyList(),
    val selectedTab: PrimaryTab = PrimaryTab.DASHBOARD,
    val previousTab: PrimaryTab = PrimaryTab.MORE,
    val activeSubModule: SubModule? = null,
    val logSourceFilter: String? = null,
    val showAlertsSheet: Boolean = false,
)

internal val VillaUiState.workerActionsAllowed: Boolean
    get() = canControlWorkers(user?.role, isOnline, isSigningOut, workerStatus, workerError)

class VillaViewModel(application: Application) : AndroidViewModel(application) {
    private val db = VillaLocalDatabase(application)
    private val repo = VillaRepository(db)
    private val manualSync = ManualSyncGate()
    private val dashboardRefresh = DashboardRefreshGate()

    private val initialSettings = repo.loadSettings()
    private val initialSnapshot = repo.loadCachedState()

    private val _uiState = MutableStateFlow(
        VillaUiState(
            state = initialSnapshot,
            settings = initialSettings,
            user = if (repo.loadToken() != null) repo.loadUser() else null,
            pendingSyncItems = repo.loadPendingSync(),
            dbStats = repo.getDbStats(),
            lastSyncTimeSec = repo.getDbStats().lastSyncEpochSec,
        )
    )
    val uiState: StateFlow<VillaUiState> = _uiState.asStateFlow()

    private var pollingJob: Job? = null
    private var workerRefresh: Job? = null
    private var backendCheckJob: Job? = null
    private var loginJob: Job? = null

    init {
        refreshNow()
        restartPollingLoop()
    }

    fun selectTab(tab: PrimaryTab) {
        _uiState.update { it.copy(selectedTab = tab, activeSubModule = null) }
    }

    fun openSubModule(module: SubModule) {
        _uiState.update {
            it.copy(
                previousTab = if (it.activeSubModule == null) it.selectedTab else it.previousTab,
                selectedTab = PrimaryTab.MORE,
                activeSubModule = module,
            )
        }
    }

    fun closeSubModule() {
        _uiState.update {
            it.copy(
                selectedTab = it.previousTab,
                activeSubModule = null,
            )
        }
    }

    fun openLogsForNode(nodeId: String) {
        _uiState.update {
            it.copy(
                selectedTab = PrimaryTab.LOGS,
                activeSubModule = null,
                logSourceFilter = nodeId,
            )
        }
    }

    fun setLogSourceFilter(source: String?) {
        _uiState.update { it.copy(logSourceFilter = source) }
    }

    fun setShowAlertsSheet(show: Boolean) {
        _uiState.update { it.copy(showAlertsSheet = show) }
    }

    fun dismissBanner() {
        _uiState.update { it.copy(bannerMessage = null) }
    }

    fun dismissCascadeTrace() {
        _uiState.update { it.copy(cascadeTrace = emptyList()) }
    }

    private fun restartPollingLoop() {
        pollingJob?.cancel()
        val intervalSec = _uiState.value.settings.refreshIntervalSeconds
        if (intervalSec <= 0) return
        pollingJob = viewModelScope.launch {
            while (isActive) {
                delay(intervalSec * 1000L)
                refreshDashboard(silent = true)
            }
        }
    }

    fun refreshNow(silent: Boolean = false) {
        viewModelScope.launch { refreshDashboard(silent) }
    }

    private suspend fun refreshDashboard(silent: Boolean) {
        val token = repo.loadToken()
        dashboardRefresh.runIfIdleFor(token) { isCurrent ->
            _uiState.update { it.copy(isRefreshing = !silent) }
            try {
                val res = repo.ensureSessionAndRefresh(_uiState.value.settings)
                val activeToken = repo.loadToken()
                if (!isCurrent() || (token != activeToken && (res is RepoResult.Live || activeToken != null))) {
                    return@runIfIdleFor
                }
                when (res) {
                    is RepoResult.Live -> applyNewState(res.data, isOnline = true, message = res.message)
                    is RepoResult.Error -> _uiState.update {
                        it.copy(
                            isOnline = false,
                            user = repo.loadUser(),
                            pendingSyncItems = repo.loadPendingSync(),
                            dbStats = repo.getDbStats(),
                            bannerMessage = if (silent) it.bannerMessage else "Offline-Modus (SQLite-Cache): ${res.message}",
                        )
                    }
                    is RepoResult.OfflineQueued -> Unit
                }
            } finally {
                if (isCurrent()) _uiState.update { it.copy(isRefreshing = false) }
            }
        }
    }

    fun flushSyncQueue() {
        viewModelScope.launch {
            manualSync.runIfIdle {
                _uiState.update { it.copy(isSyncingQueue = true) }
                try {
                    when (val res = repo.flushSyncQueue(_uiState.value.settings)) {
                        is RepoResult.Live -> applyNewState(res.data, isOnline = true, message = res.message)
                        is RepoResult.Error -> _uiState.update {
                            it.copy(
                                isOnline = false,
                                pendingSyncItems = repo.loadPendingSync(),
                                bannerMessage = "Sync fehlgeschlagen: ${res.message}",
                            )
                        }
                        is RepoResult.OfflineQueued -> Unit
                    }
                } finally {
                    _uiState.update { it.copy(isSyncingQueue = false) }
                }
            }
        }
    }

    private fun applyNewState(
        newState: VillaStateResponse,
        isOnline: Boolean,
        message: String? = null,
        trace: List<String> = emptyList(),
    ) {
        if (!isOnline || !_uiState.value.isOnline) workerRefresh?.cancel()
        _uiState.update { curr ->
            val liveNodes = newState.nodes.filter { it.status == "ONLINE" && it.lastHeartbeatAt > 0L }
            val cpuNext = if (liveNodes.isNotEmpty()) {
                (curr.cpuHistory + newState.summary.avgCpuPct.toFloat()).takeLast(16)
            } else {
                emptyList()
            }
            val liveGpuNodes = liveNodes.filter { it.vramTotalGb > 0.0 }
            val gpuNext = if (liveGpuNodes.isNotEmpty()) {
                (curr.gpuHistory + newState.summary.avgGpuPct.toFloat()).takeLast(16)
            } else {
                emptyList()
            }
            val activeLat = newState.cascadeProviders
                .firstOrNull { it.enabled == 1 && it.status == "AKTIV" }
                ?.latencyMs?.toFloat()
            val latNext = if (activeLat != null) {
                (curr.latencyHistory + activeLat).takeLast(16)
            } else {
                emptyList()
            }

            curr.copy(
                state = newState,
                user = newState.user ?: curr.user ?: repo.loadUser(),
                isOnline = isOnline,
                workerError = workerErrorAfterDashboardConnection(curr.isOnline, isOnline, curr.workerStatus, curr.workerError),
                isRefreshing = false,
                lastSyncTimeSec = if (isOnline) System.currentTimeMillis() / 1000L else curr.lastSyncTimeSec,
                pendingSyncItems = repo.loadPendingSync(),
                dbStats = repo.getDbStats(),
                bannerMessage = message ?: curr.bannerMessage,
                cascadeTrace = if (trace.isNotEmpty()) trace else curr.cascadeTrace,
                cpuHistory = cpuNext,
                gpuHistory = gpuNext,
                latencyHistory = latNext,
            )
        }
        if (isOnline) refreshWorkers()
    }

    private fun refreshWorkers() {
        if (workerRefresh?.isActive == true) return
        val initial = _uiState.value
        if (!initial.isOnline || initial.isSigningOut) return
        val user = initial.user?.takeIf { it.role == "admin" } ?: return
        val token = repo.loadToken() ?: return
        val base = initial.settings.baseUrl
        workerRefresh = viewModelScope.launch {
            val result = runCatching { ApiClient.workerStatus(base, token) }
            if (!isActive || token != repo.loadToken()) return@launch
            _uiState.update { current ->
                if (!current.isOnline || current.isSigningOut || current.settings.baseUrl != base ||
                    current.user?.id != user.id || current.user?.role != "admin") {
                    current
                } else {
                    val snapshot = workerRefreshSnapshot(current.workerStatus, current.workerReceivedMs,
                        result, android.os.SystemClock.elapsedRealtime())
                    current.copy(workerStatus = snapshot.status, workerReceivedMs = snapshot.receivedMs,
                        workerError = snapshot.error)
                }
            }
        }
    }

    // The calling dialog owns the invitation. Never put its code in UI state or storage.
    suspend fun changeWorkerAccess(worker: String, revoke: Boolean): String? {
        val ui = _uiState.value
        check(ui.workerActionsAllowed)
        val token = checkNotNull(repo.loadToken())
        try {
            val code = if (revoke) {
                ApiClient.revokeWorker(ui.settings.baseUrl, token, worker)
                null
            } else {
                ApiClient.inviteWorker(ui.settings.baseUrl, token, worker)
            }
            check(token == repo.loadToken() && _uiState.value.user?.role == "admin")
            if (revoke) _uiState.update { it.copy(bannerMessage = "Zugang für $worker widerrufen.") }
            return code
        } finally {
            if (token == repo.loadToken()) {
                workerRefresh?.cancel()
                refreshWorkers()
            }
        }
    }

    fun setIntake(worker: String, paused: Boolean) {
        val ui = _uiState.value
        if (!ui.workerActionsAllowed || ui.updatingWorker != null) return
        val node = ui.workerStatus?.workers?.firstOrNull { it.worker == worker } ?: return
        if (!node.acceptsJobs || node.paused == null || node.paused == paused) return
        val token = repo.loadToken() ?: return
        _uiState.update { it.copy(updatingWorker = worker) }
        viewModelScope.launch {
            val result = runCatching { ApiClient.setIntake(ui.settings.baseUrl, token, worker, paused) }
            if (!isActive || token != repo.loadToken()) return@launch
            _uiState.update {
                it.copy(
                    updatingWorker = null,
                    workerStatus = null,
                    bannerMessage = when {
                        result.isFailure -> "Änderung der Auftragsannahme nicht bestätigt."
                        paused -> "$worker nimmt keine neuen Aufträge an. Laufende Aufträge bleiben aktiv."
                        else -> "$worker nimmt wieder Aufträge an."
                    },
                )
            }
            workerRefresh?.cancel()
            refreshWorkers()
        }
    }

    // Never queue an optimization change for offline replay. The API remains
    // authoritative for permissions, report hashes and compare-and-set revisions.
    suspend fun <T> autopilotRequest(block: suspend (String, String) -> T): T {
        val ui = _uiState.value
        check(ui.isOnline && !ui.isSigningOut && ui.user?.role == "admin") { "Live-Administratoranmeldung erforderlich." }
        val token = checkNotNull(repo.loadToken()) { "Anmeldung erforderlich." }
        val base = ui.settings.baseUrl
        val result = block(base, token)
        val current = _uiState.value
        check(token == repo.loadToken() && current.settings.baseUrl == base &&
            current.adminSessionRevision == ui.adminSessionRevision && current.isOnline && !current.isSigningOut &&
            current.user?.id == ui.user?.id && current.user?.role == "admin") {
            "Sitzung oder Backend gewechselt. Bitte neu laden."
        }
        return result
    }

    fun queueDiagnostics() {
        val ui = _uiState.value
        if (!ui.workerActionsAllowed || ui.submittingDiagnostics) return
        val token = repo.loadToken() ?: return
        _uiState.update { it.copy(submittingDiagnostics = true) }
        viewModelScope.launch {
            val result = runCatching { ApiClient.queueDiagnostics(ui.settings.baseUrl, token) }
            if (!isActive || token != repo.loadToken()) return@launch
            _uiState.update {
                it.copy(
                    submittingDiagnostics = false,
                    bannerMessage = diagnosticQueueMessage(result),
                )
            }
            workerRefresh?.cancel()
            refreshWorkers()
        }
    }

    fun createJob(title: String, jobType: String, priority: String, nodeId: String, routeLabel: String, checkpointEnabled: Boolean) {
        viewModelScope.launch {
            runMutation(
                "/api/v1/jobs",
                mapOf("title" to title, "job_type" to jobType, "priority" to priority, "node_id" to nodeId, "route_label" to routeLabel, "checkpoint_enabled" to checkpointEnabled),
                "Job erstellen: $title",
            )
        }
    }

    fun performJobAction(jobId: String, action: String) {
        viewModelScope.launch {
            val label = when (action) {
                "pause" -> "Job pausieren ($jobId)"
                "resume" -> "Job fortsetzen ($jobId)"
                "cancel" -> "Job abbrechen ($jobId)"
                else -> "Job wiederholen ($jobId)"
            }
            runMutation("/api/v1/jobs/action", mapOf("job_id" to jobId, "action" to action), label)
        }
    }

    fun performNodeAction(nodeId: String, action: String) {
        viewModelScope.launch {
            val label = when (action) {
                "heartbeat" -> "Node-Heartbeat ($nodeId)"
                "maintenance_toggle" -> "Wartungsmodus umschalten ($nodeId)"
                else -> "Node-Agent neustarten ($nodeId)"
            }
            runMutation("/api/v1/nodes/action", mapOf("node_id" to nodeId, "action" to action), label)
        }
    }

    fun updateCascadeProvider(providerId: String, enabled: Boolean, priority: Int, defaultModel: String) {
        viewModelScope.launch {
            runMutation(
                "/api/v1/cascade/update",
                mapOf("provider_id" to providerId, "enabled" to enabled, "priority" to priority, "default_model" to defaultModel),
                "Cascade-Provider aktualisieren ($providerId)",
            )
        }
    }

    fun toggleRoutingRule(ruleId: String, enabled: Boolean) {
        viewModelScope.launch {
            runMutation("/api/v1/cascade/update", mapOf("rule_id" to ruleId, "enabled" to enabled), "Routing-Regel ändern ($ruleId)")
        }
    }

    fun testCascade() {
        viewModelScope.launch { runMutation("/api/v1/cascade/test", emptyMap(), "Free-Route-Hunter Cascade testen") }
    }

    fun registerRunner(platform: String, runnerName: String, gpuSpec: String, remainingMinutes: Int) {
        viewModelScope.launch {
            runMutation(
                "/api/v1/runners/register",
                mapOf("platform" to platform, "runner_name" to runnerName, "gpu_spec" to gpuSpec, "remaining_minutes" to remainingMinutes),
                "Runner registrieren ($platform)",
            )
        }
    }

    fun sendRunnerHeartbeat(runnerId: String, action: String = "heartbeat") {
        viewModelScope.launch {
            val label = when (action) {
                "prepare_handoff" -> "Übergabe starten ($runnerId)"
                "complete_handoff" -> "Übergabe abschließen ($runnerId)"
                else -> "Runner-Heartbeat ($runnerId)"
            }
            runMutation("/api/v1/runners/heartbeat", mapOf("runner_id" to runnerId, "action" to action), label)
        }
    }

    fun tunnelAction(tunnelId: String, action: String) {
        viewModelScope.launch {
            val label = if (action == "rotate_keys") "Tunnel-Schlüssel rotieren ($tunnelId)" else "Tunnel prüfen ($tunnelId)"
            runMutation("/api/v1/tunnels/action", mapOf("tunnel_id" to tunnelId, "action" to action), label)
        }
    }

    fun handoffCheckpoint(checkpointId: String, targetRunner: String) {
        viewModelScope.launch {
            runMutation(
                "/api/v1/checkpoints/handoff",
                mapOf("checkpoint_id" to checkpointId, "target_runner" to targetRunner),
                "Checkpoint übernehmen ($checkpointId → $targetRunner)",
            )
        }
    }

    fun acknowledgeAlert(alertId: String? = null, ackAll: Boolean = false) {
        viewModelScope.launch {
            val payload = if (ackAll) mapOf("all" to true) else mapOf("alert_id" to alertId)
            runMutation("/api/v1/alerts/ack", payload, "Alarmierung bestätigen")
        }
    }

    private suspend fun runMutation(
        endpoint: String,
        payload: Map<String, Any?>,
        descriptionDe: String,
    ) {
        val curr = _uiState.value
        when (
            val res = repo.executeMutation(
                settings = curr.settings,
                currentState = curr.state,
                endpoint = endpoint,
                payloadWithoutMutationId = payload,
                descriptionDe = descriptionDe,
            )
        ) {
            is RepoResult.Live -> applyNewState(res.data, isOnline = true, message = res.message, trace = res.trace)
            is RepoResult.OfflineQueued -> applyNewState(res.data, isOnline = false, message = res.message)
            is RepoResult.Error -> _uiState.update { it.copy(user = repo.loadUser(), bannerMessage = res.message) }
        }
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings): Boolean {
        val current = _uiState.value.settings
        val next = transform(current)
        val changedOrigin = next.baseUrl != current.baseUrl
        if (changedOrigin && parseBackendOrigin(next.baseUrl) == null) {
            _uiState.update { it.copy(bannerMessage = INVALID_BACKEND_ADDRESS) }
            return false
        }
        if (changedOrigin && loginJob?.isActive == true) {
            _uiState.update { it.copy(bannerMessage = "Warte, bis die Anmeldung beendet ist, bevor du den Server wechselst.") }
            return false
        }
        if (changedOrigin && repo.loadToken() != null) {
            _uiState.update { it.copy(bannerMessage = BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT) }
            return false
        }
        repo.saveSettings(next)
        if (changedOrigin) backendCheckJob?.cancel()
        _uiState.update {
            if (changedOrigin) it.copy(settings = next, backendCheckMessage = null, isCheckingBackend = false)
            else it.copy(settings = next)
        }
        if (next.refreshIntervalSeconds != current.refreshIntervalSeconds) restartPollingLoop()
        return true
    }

    fun testBackendHealth(requestedUrl: String) {
        val saved = _uiState.value.settings.baseUrl
        if (requestedUrl != saved || _uiState.value.isCheckingBackend) return
        _uiState.update { it.copy(isCheckingBackend = true, backendCheckMessage = null) }
        backendCheckJob = viewModelScope.launch {
            val message = when (val result = repo.testHealth(saved)) {
                is RepoResult.Live -> result.message
                is RepoResult.Error -> result.message
                is RepoResult.OfflineQueued -> null
            }
            _uiState.update {
                if (it.settings.baseUrl == saved) it.copy(backendCheckMessage = message, isCheckingBackend = false)
                else it
            }
        }
    }

    fun login(username: String, password: String, setupCode: String? = null) {
        if (loginJob?.isActive == true || _uiState.value.isSigningOut) return
        loginJob = viewModelScope.launch {
            when (val res = repo.login(_uiState.value.settings, username, password, setupCode)) {
                is RepoResult.Live -> {
                    workerRefresh?.cancel()
                    _uiState.update {
                        it.copy(user = res.data, bannerMessage = res.message, workerStatus = null,
                            workerError = null, submittingDiagnostics = false, updatingWorker = null, isOnline = false,
                            adminSessionRevision = it.adminSessionRevision + 1)
                    }
                    refreshNow()
                }
                is RepoResult.Error -> _uiState.update { it.copy(user = repo.loadUser(), bannerMessage = res.message) }
                is RepoResult.OfflineQueued -> Unit
            }
        }
    }

    fun logout() {
        if (_uiState.value.isSigningOut || loginJob?.isActive == true) return
        _uiState.update { it.copy(isSigningOut = true, adminSessionRevision = it.adminSessionRevision + 1) }
        viewModelScope.launch {
            val result = repo.logout(_uiState.value.settings)
            workerRefresh?.cancel()
            _uiState.update {
                it.copy(
                    user = null,
                    workerStatus = null, workerError = null, submittingDiagnostics = false, updatingWorker = null,
                    isOnline = false,
                    isSigningOut = false,
                    bannerMessage = backendLogoutMessage(result),
                )
            }
        }
    }
}
