package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.data.InfinityPlan
import com.villacomputer.app.data.InfinityPlanClient
import com.villacomputer.app.data.InfinityPlanProtocol
import com.villacomputer.app.data.ForgePolicy
import com.villacomputer.app.data.ToolForgeClient
import com.villacomputer.app.ui.VillaViewModel
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.theme.LocalVillaColors
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** Fixed, local audit only. Parent keys the composition to the live admin session. */
@Composable
internal fun InfinityPlanPanel(vm: VillaViewModel) {
    val colors = LocalVillaColors.current
    val scope = rememberCoroutineScope()
    var plans by remember { mutableStateOf<List<InfinityPlan>?>(null) }
    var policy by remember { mutableStateOf<ForgePolicy?>(null) }
    var detail by remember { mutableStateOf<InfinityPlan?>(null) }
    var selected by remember { mutableStateOf<String?>(null) }
    var confirmation by remember { mutableStateOf<InfinityPlan?>(null) }
    var project by remember { mutableStateOf(".") }
    var worker by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var showAll by remember { mutableStateOf(false) }

    fun request(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        error = false
        confirmation = null
        scope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // A failed/lost response may have accepted a mutation; invalidate
                // all server state and require explicit refresh before another one.
                plans = null
                policy = null
                detail = null
                error = true
            } finally {
                busy = false
            }
        }
    }

    suspend fun reload(id: String? = selected) {
        plans = null
        policy = null
        detail = null
        val (list, intake, loadedDetail) = vm.autopilotRequest { base, token ->
            val list = InfinityPlanClient.list(base, token)
            val intake = ToolForgeClient.policy(base, token)
            val chosen = id?.takeIf { candidate -> list.any { it.id == candidate } }
            Triple(list, intake, chosen?.let { InfinityPlanClient.detail(base, token, it) })
        }
        plans = list
        policy = intake
        detail = loadedDetail
        selected = loadedDetail?.id
    }

    LaunchedEffect(Unit) { request { reload() } }

    CompactCard {
        Text("INFINITY · MASTERPLAN", color = colors.cyan, fontSize = 11.sp, fontWeight = FontWeight.Bold)
        Text("Lokaler Zwei-Stufen-Audit", style = MaterialTheme.typography.titleLarge)
        Text("Tool Hunter → Quality Supervisor: Werkzeuginventar, danach isolierte Python-Syntaxprüfung. Kein GitHub-Entwicklungsauftrag, keine Installation, kein Release.", color = colors.mutedText)
        Text(when (policy?.paused) {
            true -> "Globale Auftragsannahme pausiert."
            false -> "Globale Auftragsannahme erlaubt."
            null -> "Globale Auftragsannahme nicht bestätigt."
        }, color = colors.mutedText)
        OutlinedTextField(
            value = project, onValueChange = { if (it.length <= 160) project = it },
            label = { Text("Relativer Projektpfad") }, singleLine = true,
            isError = !InfinityPlanProtocol.validProject(project), enabled = !busy,
            modifier = Modifier.fillMaxWidth(),
        )
        if (!InfinityPlanProtocol.validProject(project)) Text("Nur . oder relative Ordnernamen ohne .. erlaubt.", color = MaterialTheme.colorScheme.error)
        OutlinedTextField(
            value = worker, onValueChange = { if (it.length <= 64) worker = it },
            label = { Text("Registrierte Zielworker-ID") }, singleLine = true,
            isError = worker.isNotEmpty() && !InfinityPlanProtocol.validWorker(worker), enabled = !busy,
            modifier = Modifier.fillMaxWidth(),
        )
        Text("Der Server prüft, ob der angegebene Worker individuell eingeschrieben ist; ein registrierter Worker ist nicht automatisch online.", fontSize = 12.sp, color = colors.mutedText)
        Button(
            onClick = {
                request {
                    val submitted = vm.autopilotRequest { base, token -> InfinityPlanClient.create(base, token, project, worker) }
                    selected = submitted.id
                    reload(submitted.id)
                }
            },
            enabled = !busy && plans != null && policy?.paused == false &&
                InfinityPlanProtocol.validProject(project) && InfinityPlanProtocol.validWorker(worker),
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Audit-Plan anfordern") }
        OutlinedButton(onClick = { request { reload() } }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Planstatus aktualisieren") }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (error) Text("Serverantwort nicht bestätigt. Bitte Status erneut laden. Eine Änderung könnte bereits angenommen sein.", color = MaterialTheme.colorScheme.error)
        val items = plans
        when {
            items == null -> Text("Keine bestätigte Planliste.", color = colors.mutedText)
            items.isEmpty() -> Text("Keine Audit-Pläne vorhanden.", color = colors.mutedText)
            else -> {
                Text("Serverliste: ${items.size} Pläne (maximal 50)", fontWeight = FontWeight.SemiBold)
                (if (showAll) items else items.take(5)).forEach { plan ->
                    OutlinedButton(
                        onClick = { request { reload(plan.id) } }, enabled = !busy,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column {
                            Text(plan.id)
                            Text("${plan.tasks.count { it.jobState == "SUCCEEDED" }}/2 Prüfschritte · ${if (plan.paused) "pausiert" else "aktiv"}", fontSize = 12.sp)
                        }
                    }
                }
                if (items.size > 5) OutlinedButton(
                    onClick = { showAll = !showAll }, enabled = !busy, modifier = Modifier.fillMaxWidth()
                ) { Text(if (showAll) "Nur fünf neueste Pläne anzeigen" else "Alle Pläne anzeigen") }
            }
        }
        detail?.let { plan ->
            HorizontalDivider(Modifier.padding(vertical = 8.dp))
            InfinityPlanEvidence(plan)
            OutlinedButton(
                onClick = { confirmation = plan }, enabled = !busy && plan.revision < Long.MAX_VALUE,
                modifier = Modifier.fillMaxWidth()
            ) { Text(if (plan.paused) "Plan fortsetzen" else "Plan pausieren") }
        }
    }

    confirmation?.let { snapshot ->
        AlertDialog(
            onDismissRequest = { confirmation = null },
            title = { Text(if (snapshot.paused) "Plan fortsetzen?" else "Plan pausieren?") },
            text = { Text("Nur neue Zuweisungen für diesen Plan ändern sich. Laufende Aufträge bleiben aktiv. Der Server prüft Revision ${snapshot.revision}.") },
            confirmButton = {
                Button(
                    onClick = {
                        request {
                            vm.autopilotRequest { base, token -> InfinityPlanClient.setPaused(base, token, snapshot, !snapshot.paused) }
                            reload(snapshot.id)
                        }
                    },
                    enabled = !busy && detail?.id == snapshot.id && detail?.revision == snapshot.revision && detail?.paused == snapshot.paused,
                ) { Text("Bestätigen") }
            },
            dismissButton = { TextButton(onClick = { confirmation = null }) { Text("Abbrechen") } },
        )
    }
}

/** Render only validated evidence; completion of this audit never authorizes a release. */
@Composable
internal fun InfinityPlanEvidence(plan: InfinityPlan) {
    val colors = LocalVillaColors.current
    Text("Plan ${plan.id}", fontWeight = FontWeight.Bold)
    Text("Projekt: ${plan.project} · Worker: ${plan.targetWorker}", color = colors.mutedText)
    Text("Revision ${plan.revision} · ${if (plan.paused) "Pausiert" else "Neue Planzuweisungen erlaubt"}", fontSize = 12.sp)
    if (plan.globalIntakePaused) Text("Globale Auftragsannahme ist zusätzlich pausiert.", color = MaterialTheme.colorScheme.error)
    plan.tasks.forEach { task ->
        Text("${task.step}. ${task.role}: ${infinityTaskState(task.state)}", fontWeight = FontWeight.SemiBold)
        if (task.dependsOn.isNotEmpty()) Text("Abhängig von Schritt 1", fontSize = 12.sp)
        Text("Job: ${task.jobId} · Versuche: ${task.attempts}/1", fontSize = 12.sp, color = colors.mutedText)
        task.resultHash?.let { Text("Server-Beleg SHA-256: $it", fontSize = 12.sp, color = colors.mutedText) }
    }
    Text(if (plan.allTasksSucceeded) "Beide Audit-Schritte laut Server erfolgreich." else "Audit nicht abgeschlossen.")
    Text("Release-Freigabe: nein. Pausieren beendet keine laufenden Aufträge.", color = colors.mutedText)
}

private fun infinityTaskState(state: String): String = when (state) {
    "QUEUED" -> "Wartet auf Zuweisung"
    "WAITING_DEPENDENCY" -> "Wartet auf Schritt 1"
    "BLOCKED" -> "Vorheriger Schritt nicht erfolgreich"
    "LEASED" -> "Zugewiesen"
    "RUNNING" -> "Läuft"
    "SUCCEEDED" -> "Erfolgreich"
    "FAILED" -> "Fehlgeschlagen"
    "CANCEL_REQUESTED" -> "Abbruch angefordert"
    "CANCELLED" -> "Abgebrochen"
    else -> "Unbestätigt"
}
