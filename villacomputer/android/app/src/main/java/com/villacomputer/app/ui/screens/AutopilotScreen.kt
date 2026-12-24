package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.data.AutopilotClient
import com.villacomputer.app.model.*
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.VillaViewModel
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.theme.LocalVillaColors
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

@Composable
fun AutopilotScreen(vm: VillaViewModel, ui: VillaUiState) {
    if (!ui.isOnline || ui.isSigningOut || ui.user?.role != "admin") {
        Column(Modifier.fillMaxSize().padding(16.dp)) {
            Text("Autopilot Control Center", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(8.dp))
            Text("Live-Administratoranmeldung erforderlich. Keine Änderungen im Offline-Modus.")
        }
        return
    }
    key(ui.settings.baseUrl, ui.user.id, ui.adminSessionRevision) {
        AutopilotLive(vm)
    }
}

private data class ConfirmAction(val title: String, val detail: String, val action: suspend () -> Unit)

@Composable
private fun AutopilotLive(vm: VillaViewModel) {
    val vc = LocalVillaColors.current
    val scope = rememberCoroutineScope()
    var jobs by remember { mutableStateOf<List<AuditJob>?>(null) }
    var review by remember { mutableStateOf<OptimizationReview?>(null) }
    var policy by remember { mutableStateOf<DispatchPolicy?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var confirm by remember { mutableStateOf<ConfirmAction?>(null) }

    fun runRequest(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        error = null
        notice = null
        scope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // A lost response must not be interpreted as a successful change.
                // Discard decision snapshots and require a fresh read before retry.
                review = null
                policy = null
                jobs = null
                error = if (e is java.io.IOException) e.message
                    else "Antwort nicht bestätigt. Bitte Status erneut laden."
            } finally {
                busy = false
            }
        }
    }
    suspend fun reload() {
        jobs = null
        review = null
        policy = null
        val loaded = vm.autopilotRequest { base, token ->
            AutopilotClient.jobs(base, token) to AutopilotClient.policy(base, token)
        }
        jobs = loaded.first
        policy = loaded.second
    }

    LaunchedEffect(Unit) { runRequest { reload() } }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            CompactCard {
                Text("QUANTUM INFINITY", color = vc.cyan, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                Text("Autopilot Control Center", style = MaterialTheme.typography.titleLarge)
                Text("Live-Audit · Planung · kontrollierte Änderung · Rollback", color = vc.mutedText)
                Spacer(Modifier.height(8.dp))
                if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
                error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                notice?.let { Text(it, color = vc.cyan) }
                OutlinedButton(onClick = { runRequest { reload() } }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                    Text("Serverstatus laden")
                }
                Button(onClick = {
                    runRequest {
                        val job = vm.autopilotRequest { base, token -> AutopilotClient.create(base, token) }
                        notice = "Audit ${job.id} angenommen. Ausführung durch einen verfügbaren Worker erforderlich."
                        reload()
                    }
                }, enabled = !busy && jobs != null, modifier = Modifier.fillMaxWidth()) { Text("Neuen Ressourcen-Audit anfordern") }
            }
        }
        item(key = "infinity-plan") { InfinityPlanPanel(vm) }
        item(key = "tool-forge") { ToolForgePanel(vm) }
        item {
            CompactCard {
                Text("Auftragssteuerung", fontWeight = FontWeight.Bold)
                val p = policy
                if (p == null) {
                    Text("Nicht geladen", color = vc.mutedText)
                } else {
                    Text(if (p.limit == null) "Dateianalysen: kein zusätzliches Limit" else "Dateianalysen: maximal ${p.limit} aktive Zuweisung")
                    Text("Aktive Zuweisungen: ${p.activeLeases} · Revision ${p.revision}", color = vc.mutedText)
                    if (p.rollbackAvailable) {
                        OutlinedButton(onClick = {
                            confirm = ConfirmAction("Richtlinie zurücksetzen?", "Die vorherige Auftragssteuerung wird wiederhergestellt. Laufende Jobs werden nicht beendet.") {
                                val result = vm.autopilotRequest { base, token -> AutopilotClient.rollback(base, token, p.revision) }
                                policy = result
                                notice = "Rollback vom Server bestätigt."
                            }
                        }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Rollback") }
                    }
                    p.history.take(5).forEach { h ->
                        Text("Revision ${h.revision}: ${h.action} · ${h.previousLimit ?: "unbegrenzt"} → ${h.newLimit ?: "unbegrenzt"}", fontSize = 12.sp)
                    }
                }
            }
        }
        item { Text("Ressourcen-Audits", fontWeight = FontWeight.Bold) }
        if (jobs == null) item { Text("Noch keine bestätigte Serverliste.") }
        if (jobs?.isEmpty() == true) item { Text("Keine Audit-Aufträge vorhanden.") }
        items(jobs.orEmpty(), key = { it.id }) { job ->
            CompactCard {
                Text(job.id, fontWeight = FontWeight.SemiBold)
                Text(job.state, color = vc.mutedText)
                OutlinedButton(
                    onClick = {
                        runRequest {
                            review = null
                            review = vm.autopilotRequest { base, token -> AutopilotClient.review(base, token, job.id) }
                        }
                    },
                    enabled = !busy && job.state == "SUCCEEDED",
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("Optimierungsvorschau öffnen") }
            }
        }
        review?.let { r ->
            item {
                CompactCard {
                    Text("Bericht ${r.jobId}", fontWeight = FontWeight.Bold)
                    Text("Messzeit (Unix): ${r.measuredAt} · Planungsfreigabe erlaubt keine Ausführung.")
                    if (r.proposals.isEmpty()) Text("Keine überprüfbaren ausgelösten Regeln.")
                }
            }
            items(r.proposals, key = { it.rule }) { p ->
                CompactCard {
                    Text(p.rule, fontWeight = FontWeight.Bold)
                    Text("${p.metric}: ${p.measuredValue} % · Schwelle ${p.comparison} ${p.threshold} %")
                    Text(p.proposal)
                    Text("Entscheidung: ${p.decision}", color = vc.mutedText)
                    if (p.decision == "pending") {
                        for ((decision, label) in listOf("approved_for_planning" to "Planung freigeben", "rejected" to "Ablehnen")) {
                            OutlinedButton(onClick = {
                                confirm = ConfirmAction(label, "Nur diese Regel im aktuellen Bericht wird dokumentiert. Keine Änderung der Auftragssteuerung.") {
                                    review = vm.autopilotRequest { base, token ->
                                        AutopilotClient.decide(base, token, r.jobId, p.rule, decision, r.reportHash)
                                    }
                                    notice = "Entscheidung vom Server bestätigt."
                                }
                            }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text(label) }
                        }
                    }
                    val current = policy
                    if (p.decision == "approved_for_planning" && p.rule in setOf("cpu_pressure", "memory_pressure") &&
                        current != null && current.limit == null) {
                        Button(onClick = {
                            confirm = ConfirmAction("Dateianalysen begrenzen?", "Global maximal eine aktive Dateianalyse-Zuweisung. Laufende Aufträge bleiben bestehen. Die Änderung ist reversibel und setzt einen aktuellen Bericht voraus.") {
                                policy = vm.autopilotRequest { base, token ->
                                    AutopilotClient.apply(base, token, r.jobId, p.rule, r.reportHash, current.revision)
                                }
                                notice = "Auftragsrichtlinie vom Server bestätigt."
                            }
                        }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Limit ausdrücklich anwenden") }
                    }
                }
            }
        }
    }
    confirm?.let { pending ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text(pending.title) },
            text = { Text(pending.detail) },
            confirmButton = {
                Button(onClick = {
                    confirm = null
                    runRequest { pending.action() }
                }, enabled = !busy) { Text("Bestätigen") }
            },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text("Abbrechen") } },
        )
    }
}
