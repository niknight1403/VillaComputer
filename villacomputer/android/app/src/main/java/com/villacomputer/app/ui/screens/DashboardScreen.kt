package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.AltRoute
import androidx.compose.material.icons.automirrored.rounded.FactCheck
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import android.os.SystemClock
import kotlinx.coroutines.delay
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.ComputeJob
import com.villacomputer.app.data.DiagnosticAvailability
import com.villacomputer.app.ui.workerActionsAllowed
import com.villacomputer.app.data.completedDiagnosticHistory
import com.villacomputer.app.model.WorkerStatus
import com.villacomputer.app.data.diagnosticAvailability
import com.villacomputer.app.ui.PrimaryTab
import com.villacomputer.app.ui.SubModule
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors

@Composable
fun DashboardScreen(
    ui: VillaUiState,
    onNavigateTab: (PrimaryTab) -> Unit,
    onOpenSubModule: (SubModule) -> Unit,
    onJobAction: (String, String) -> Unit,
    onOpenAlerts: () -> Unit,
    onRefresh: () -> Unit,
    onDiagnostics: () -> Unit,
    onIntake: (String, Boolean) -> Unit,
    onAccess: suspend (String, Boolean) -> String?,
) {
    val access = remember(ui.user?.id, ui.user?.role, ui.settings.baseUrl, ui.workerActionsAllowed) { mutableStateOf<AccessRequest?>(null) }
    access.value?.takeIf { ui.workerActionsAllowed }?.let { request ->
        WorkerAccessDialog(request, onAccess) { access.value = null }
    }
    val vc = LocalVillaColors.current
    val summary = ui.state.summary
    val activeJobs = ui.state.jobs.filter { it.status == "LÄUFT" || it.status == "PAUSIERT" }.take(3)
    val openAlerts = ui.state.alerts.filter { it.acknowledged == 0 }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. Alert highlight if unacknowledged alerts exist
        if (openAlerts.isNotEmpty()) {
            val topAlert = openAlerts.first()
            val alertColor = statusColor(topAlert.severity, vc)
            item {
                CompactCard(
                    onClick = onOpenAlerts,
                    borderColor = alertColor.copy(alpha = 0.6f),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Rounded.Warning, null, tint = alertColor, modifier = Modifier.size(20.dp))
                            Spacer(Modifier.width(8.dp))
                            Column {
                                Text(
                                    "${openAlerts.size} offene Alarmierung(en)",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = alertColor,
                                )
                                Text(
                                    topAlert.title,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.Medium,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                        Icon(Icons.Rounded.ChevronRight, null, tint = vc.mutedText)
                    }
                }
            }
        }

        item {
            WorkerPanel(ui, onRefresh, onDiagnostics, onIntake, { access.value = it }) { onOpenSubModule(SubModule.SETTINGS) }
        }

        // Only display cluster health if the separate cluster API reports actual nodes.
        if (summary.nodesTotal > 0) item {
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column {
                        Text("Cluster-Gesamtstatus", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text(
                            "${ui.state.backend.clusterId} · ${if (ui.isOnline) "Live-Sync" else "SQLite-Cache"}",
                            fontSize = 11.sp,
                            color = vc.mutedText,
                        )
                    }
                    StatusBadge(
                        text = if (summary.nodesOffline > 0) "TEILAUSFALL" else if (summary.nodesWarning > 0) "WARNUNG" else "GESUND",
                        color = if (summary.nodesOffline > 0) vc.red else if (summary.nodesWarning > 0) vc.amber else vc.green,
                    )
                }
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    KpiMiniBox(
                        label = "Nodes Online",
                        value = "${summary.nodesOnline}/${summary.nodesTotal}",
                        accent = vc.green,
                        modifier = Modifier.weight(1f),
                        onClick = { onNavigateTab(PrimaryTab.NODES) },
                    )
                    KpiMiniBox(
                        label = "Aktive Jobs",
                        value = "${summary.jobsRunning}",
                        accent = vc.cyan,
                        modifier = Modifier.weight(1f),
                        onClick = { onNavigateTab(PrimaryTab.JOBS) },
                    )
                    KpiMiniBox(
                        label = "Tunnel",
                        value = "${summary.activeTunnels}",
                        accent = vc.green,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.TUNNELS) },
                    )
                    KpiMiniBox(
                        label = "Kosten",
                        value = formatEuro(summary.totalCostEur),
                        accent = if (summary.totalCostEur > 0.0) vc.amber else vc.cyan,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.CASCADE) },
                    )
                }
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    MetricBar(
                        label = "Ø CPU-Last",
                        valueText = "${summary.avgCpuPct} %",
                        fraction = summary.avgCpuPct / 100f,
                        color = vc.cyan,
                        modifier = Modifier.weight(1f),
                    )
                    MetricBar(
                        label = "Ø GPU-Last",
                        valueText = "${summary.avgGpuPct} %",
                        fraction = summary.avgGpuPct / 100f,
                        color = vc.green,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }

        // 3. Live-Metriken Sparklines
        if (summary.nodesTotal > 0) item {
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Live-Metriken (Echtzeit-Verlauf)", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            "Stand ${formatClockDe(ui.lastSyncTimeSec)}",
                            fontSize = 11.sp,
                            fontFamily = FontFamily.Monospace,
                            color = vc.mutedText,
                        )
                        IconButton(
                            onClick = onRefresh,
                            modifier = Modifier.size(32.dp),
                        ) {
                            Icon(Icons.Rounded.Refresh, contentDescription = "Metriken aktualisieren", tint = vc.cyan, modifier = Modifier.size(16.dp))
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ui.cpuHistory.lastOrNull()?.let { "CPU ${it.toInt()}%" } ?: "CPU —", fontSize = 11.sp, color = vc.cyan, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(4.dp))
                        SparklineChart(ui.cpuHistory, vc.cyan, modifier = Modifier.fillMaxWidth().height(42.dp))
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ui.gpuHistory.lastOrNull()?.let { "GPU ${it.toInt()}%" } ?: "GPU —", fontSize = 11.sp, color = vc.green, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(4.dp))
                        SparklineChart(ui.gpuHistory, vc.green, modifier = Modifier.fillMaxWidth().height(42.dp))
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ui.latencyHistory.lastOrNull()?.let { "API ${it.toInt()}ms" } ?: "API —", fontSize = 11.sp, color = vc.amber, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(4.dp))
                        SparklineChart(ui.latencyHistory, vc.amber, maxValue = 500f, modifier = Modifier.fillMaxWidth().height(42.dp))
                    }
                }
            }
        }

        // 4. Aktive GPU-/CPU-Jobs
        item {
            SectionHeader(
                title = "AKTIVE GPU- & CPU-JOBS",
                actionLabel = "Alle Jobs →",
                onAction = { onNavigateTab(PrimaryTab.JOBS) },
            )
        }
        items(activeJobs, key = { it.id }) { job ->
            DashboardJobRow(job = job, onJobAction = onJobAction, onClick = { onNavigateTab(PrimaryTab.JOBS) })
        }

        // 5. Agentenstatus
        item {
            SectionHeader(title = "AGENTEN- & DIENSTSTATUS")
        }
        item {
            CompactCard {
                val agents = listOf(
                    Triple("Orchestrator", ui.state.nodes.firstOrNull { it.type == "HETZNER_MASTER" }?.agentStatus ?: "UNBEKANNT", Icons.Rounded.Hub),
                    Triple("Free-Route-Hunter", ui.state.cascadeProviders.firstOrNull { it.enabled == 1 }?.let { "AKTIV · ${it.name}" } ?: "STANDBY", Icons.AutoMirrored.Rounded.AltRoute),
                    Triple("Checkpoint-Watcher", "${ui.state.checkpoints.size} Gesichert", Icons.Rounded.Save),
                    Triple("Tunnel-Guard (WG/SSH)", "${summary.activeTunnels} Aktiv", Icons.Rounded.VpnKey),
                )
                agents.forEachIndexed { idx, (name, st, icon) ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(icon, null, tint = vc.cyan, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(10.dp))
                            Text(name, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                        }
                        StatusBadge(st, if (st.contains("AKTIV") || st.contains("Gesichert") || st.contains("Aktiv")) vc.green else vc.amber)
                    }
                    if (idx < agents.lastIndex) {
                        HorizontalDivider(color = vc.border, thickness = 0.5.dp)
                    }
                }
            }
        }

        // 6. Schnellzugriff auf Spezial-Konsolen
        item {
            SectionHeader(title = "SYSTEM-KONSOLEN")
        }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    QuickModuleTile(
                        title = "Topologie",
                        subtitle = "${ui.state.topologyLinks.size} Links",
                        icon = Icons.Rounded.AccountTree,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.TOPOLOGY) },
                    )
                    QuickModuleTile(
                        title = "API-Cascade",
                        subtitle = "${ui.state.cascadeProviders.count { it.enabled == 1 }} Provider",
                        icon = Icons.AutoMirrored.Rounded.AltRoute,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.CASCADE) },
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    QuickModuleTile(
                        title = "Ephemeral-Runner",
                        subtitle = "${ui.state.ephemeralRunners.size} Instanzen",
                        icon = Icons.Rounded.Memory,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.RUNNERS) },
                    )
                    QuickModuleTile(
                        title = "Checkpoints & Eval",
                        subtitle = "${ui.state.checkpoints.size} Snapshots",
                        icon = Icons.AutoMirrored.Rounded.FactCheck,
                        modifier = Modifier.weight(1f),
                        onClick = { onOpenSubModule(SubModule.CHECKPOINTS) },
                    )
                }
            }
        }
    }
}

@Composable
private fun WorkerPanel(
    ui: VillaUiState,
    onRefresh: () -> Unit,
    onDiagnostics: () -> Unit,
    onIntake: (String, Boolean) -> Unit,
    onAccess: (AccessRequest) -> Unit,
    onAccount: () -> Unit,
) {
    val vc = LocalVillaColors.current
    CompactCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Worker & Diagnose", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            IconButton(onClick = onRefresh, enabled = !ui.isRefreshing) {
                Icon(Icons.Rounded.Refresh, contentDescription = "Worker aktualisieren", tint = vc.cyan)
            }
        }
        val status = ui.workerStatus
        when {
            ui.user?.role != "admin" -> {
                Text("Für die Rechnerdiagnose ist ein Administratorkonto erforderlich.")
                TextButton(onClick = onAccount) { Text("Zum Konto") }
            }
            ui.isSigningOut -> Text("Abmeldung läuft …")
            !ui.isOnline -> {
                Text(if (ui.isRefreshing) "Verbinde …" else "Keine Verbindung zum Backend.")
                ReadOnlyWorkerDiagnosticHistory(status)
            }
            ui.workerError != null -> {
                Text(ui.workerError, color = vc.amber)
                ReadOnlyWorkerDiagnosticHistory(status)
            }
            status == null -> Text("Warte auf den ersten Worker-Status …")
            else -> {
                Text("Stand ${formatClockDe(status.serverTime)}", color = vc.mutedText, fontSize = 12.sp)
                TextButton(onClick = { onAccess(AccessRequest()) }) { Text("Rechner einladen") }
                // Anchor to the server clock. Readings expire even when polling is disabled.
                val received = ui.workerReceivedMs
                fun serverNow() = status.serverTime + (SystemClock.elapsedRealtime() - received) / 1000L
                val clock = produceState(serverNow(), received, status.serverTime) {
                    do {
                        value = serverNow()
                        delay(1000L)
                    } while (value < status.serverTime + 60L)
                }
                val now = serverNow().let { fresh -> if (clock.value in status.serverTime..fresh) clock.value else fresh }
                WorkerDiagnosticAvailabilityNotice(diagnosticAvailability(status.workers, now, status.serverTime))
                status.workers.forEach { node ->
                    Spacer(Modifier.height(8.dp))
                    Text(node.worker, fontWeight = FontWeight.SemiBold)
                    val accessLabel = when (node.access) {
                        "shared" -> "Gemeinsamer Zugang"
                        "individual" -> "Eigener Zugang"
                        "invited" -> "Einladung ausstehend"
                        "revoked" -> "Zugang widerrufen"
                        else -> null
                    }
                    if (accessLabel != null) {
                        Text(accessLabel, fontSize = 13.sp)
                        Row {
                            TextButton(onClick = { onAccess(AccessRequest(node.worker)) }) { Text("Neu einladen") }
                            if (node.access != "revoked") {
                                TextButton(onClick = { onAccess(AccessRequest(node.worker, revoke = true)) }) {
                                    Text("Widerrufen", color = vc.red)
                                }
                            }
                        }
                    }
                    if (!node.acceptsJobs || node.lastSeen <= 0L) return@forEach
                    OutlinedButton(
                        onClick = { node.paused?.let { onIntake(node.worker, !it) } },
                        enabled = node.paused != null && ui.updatingWorker == null,
                    ) {
                        Text(when {
                            ui.updatingWorker == node.worker -> "Ändere Auftragsannahme …"
                            node.paused == null -> "Steuerung nicht verfügbar"
                            node.paused == true -> "Auftragsannahme fortsetzen"
                            else -> "Auftragsannahme pausieren"
                        })
                    }
                    Text("${node.cpuCount} CPUs · ${node.memoryMb} MiB RAM", fontSize = 13.sp)
                    node.usageLabel(now, status.serverTime)?.let { usage ->
                        Text(usage, color = vc.cyan, fontSize = 13.sp)
                    }
                    Text(node.reportAgeLabel(now, status.serverTime), color = vc.mutedText, fontSize = 12.sp)
                }
                Button(
                    onClick = onDiagnostics,
                    enabled = !ui.submittingDiagnostics,
                    modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                ) {
                    Text(if (ui.submittingDiagnostics) "Sende …" else "Diagnose einreihen")
                }
                status.jobs.asSequence().filter { it.kind == "diagnostics" }.take(5).forEach { job ->
                    HorizontalDivider(color = vc.border)
                    DiagnosticJobRow(job)
                }
            }
        }
    }
}

@Composable
internal fun ReadOnlyWorkerDiagnosticHistory(status: WorkerStatus?) {
    val jobs = completedDiagnosticHistory(status)
    if (jobs.isNotEmpty() && status != null) {
        Text("Letzte bestätigte Diagnosewerte · nicht aktuell", fontWeight = FontWeight.SemiBold)
        Text("Stand ${formatClockDe(status.serverTime)}", fontSize = 12.sp)
        jobs.forEach { DiagnosticJobRow(it) }
    }
}

/** Heartbeat eligibility is not proof that a worker has accepted this job. */
@Composable
internal fun WorkerDiagnosticAvailabilityNotice(availability: DiagnosticAvailability) {
    val message = when (availability) {
        DiagnosticAvailability.NO_AUTHORIZED_WORKER ->
            "Kein berechtigter Rechner verbunden. Diagnosen warten in der Warteschlange."
        DiagnosticAvailability.NO_RECENT_HEARTBEAT ->
            "Keine aktuelle Rechner-Meldung. Diagnosen können in der Warteschlange bleiben."
        DiagnosticAvailability.PAUSED ->
            "Aktuell gemeldete Rechner sind pausiert. Diagnosen warten in der Warteschlange."
        DiagnosticAvailability.UNKNOWN ->
            "Auftragsannahme nicht bestätigt. Diagnosen können in der Warteschlange bleiben."
        DiagnosticAvailability.REPORTED_READY ->
            "Ein Rechner meldet Auftragsannahme. Die Diagnose wartet bis zur Übernahme."
    }
    Text(message, fontSize = 12.sp)
}

@Composable
private fun KpiMiniBox(
    label: String,
    value: String,
    accent: androidx.compose.ui.graphics.Color,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val vc = LocalVillaColors.current
    Surface(
        modifier = modifier,
        onClick = onClick,
        shape = RoundedCornerShape(10.dp),
        color = vc.graphiteElevated,
    ) {
        Column(modifier = Modifier.padding(horizontal = 8.dp, vertical = 10.dp)) {
            Text(value, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = accent, maxLines = 1)
            Spacer(Modifier.height(2.dp))
            Text(label, fontSize = 10.sp, color = vc.mutedText, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun DashboardJobRow(
    job: ComputeJob,
    onJobAction: (String, String) -> Unit,
    onClick: () -> Unit,
) {
    val vc = LocalVillaColors.current
    CompactCard(onClick = onClick) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(job.title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(2.dp))
                Text("${job.nodeId} · ${job.routeLabel}", fontSize = 11.sp, color = vc.mutedText, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Spacer(Modifier.width(8.dp))
            StatusBadge(job.status)
        }
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            MetricBar(
                label = "Priorität ${job.priority}",
                valueText = "${job.progressPct} %",
                fraction = job.progressPct / 100f,
                color = statusColor(job.status, vc),
                modifier = Modifier.weight(1f),
            )
            val isRunning = job.status == "LÄUFT"
            FilledTonalIconButton(
                onClick = { onJobAction(job.id, if (isRunning) "pause" else "resume") },
                modifier = Modifier.size(44.dp),
            ) {
                Icon(
                    imageVector = if (isRunning) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                    contentDescription = if (isRunning) "Pausieren" else "Fortsetzen",
                    tint = vc.cyan,
                )
            }
        }
    }
}

@Composable
private fun QuickModuleTile(
    title: String,
    subtitle: String,
    icon: ImageVector,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val vc = LocalVillaColors.current
    CompactCard(modifier = modifier, onClick = onClick) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, tint = vc.cyan, modifier = Modifier.size(22.dp))
            Spacer(Modifier.width(10.dp))
            Column {
                Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(subtitle, fontSize = 11.sp, color = vc.mutedText, maxLines = 1)
            }
        }
    }
}
