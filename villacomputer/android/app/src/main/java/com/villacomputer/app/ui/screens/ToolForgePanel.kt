package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.data.ForgeDetail
import com.villacomputer.app.data.ForgeJob
import com.villacomputer.app.data.ForgePolicy
import com.villacomputer.app.data.ToolForgeClient
import com.villacomputer.app.data.ToolForgeProtocol
import com.villacomputer.app.ui.VillaViewModel
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.theme.LocalVillaColors
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** Read-only tool inventory, never starts installs or executes operator-supplied commands. */
@Composable
internal fun ToolForgePanel(vm: VillaViewModel) {
    val colors = LocalVillaColors.current
    val scope = rememberCoroutineScope()
    var jobs by remember { mutableStateOf<List<ForgeJob>?>(null) }
    var policy by remember { mutableStateOf<ForgePolicy?>(null) }
    var confirmation by remember { mutableStateOf<ForgePolicy?>(null) }
    var detail by remember { mutableStateOf<ForgeDetail?>(null) }
    var project by remember { mutableStateOf(".") }
    var selected by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var showOptional by remember { mutableStateOf(false) }

    fun request(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        error = false
        scope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // No raw response/error/payload text is rendered. A lost response
                // may have accepted a job; require a fresh list before resubmission.
                jobs = null
                policy = null
                detail = null
                error = true
            } finally {
                busy = false
            }
        }
    }

    suspend fun reload(id: String? = selected) {
        jobs = null
        policy = null
        detail = null
        val loaded = vm.autopilotRequest { base, token ->
            ToolForgeClient.jobs(base, token) to ToolForgeClient.policy(base, token)
        }
        jobs = loaded.first
        policy = loaded.second
        selected = id?.takeIf { candidate -> loaded.first.any { it.id == candidate } }
        selected?.let { jobId ->
            detail = vm.autopilotRequest { base, token -> ToolForgeClient.detail(base, token, jobId) }
        }
    }

    LaunchedEffect(Unit) { request { reload() } }

    CompactCard {
        Text("VILLA TOOL FORGE", color = colors.cyan, fontSize = 11.sp, fontWeight = FontWeight.Bold)
        Text("Werkzeug-Audit", style = MaterialTheme.typography.titleLarge)
        Text("Ein lesender Auftrag für den konfigurierten Worker-Arbeitsbereich. Keine Installation oder Codeausführung aus dem Projekt.", color = colors.mutedText)
        Spacer(Modifier.height(8.dp))
        Text("Infinity-Auftragsannahme", fontWeight = FontWeight.SemiBold)
        val intake = policy
        if (intake == null) {
            Text("Nicht bestätigt", color = colors.mutedText)
        } else {
            Text(if (intake.paused) "Pausiert – keine neuen Zuweisungen" else "Neue Zuweisungen erlaubt")
            Text("Revision ${intake.revision}. Laufende Prozesse werden dadurch nicht beendet.", fontSize = 12.sp, color = colors.mutedText)
            OutlinedButton(onClick = { confirmation = intake }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text(if (intake.paused) "Infinity-Zuweisung fortsetzen" else "Infinity-Zuweisung pausieren")
            }
        }
        OutlinedTextField(
            value = project,
            onValueChange = { if (it.length <= 160) project = it },
            label = { Text("Relativer Projektpfad") },
            singleLine = true,
            isError = !ToolForgeProtocol.validProject(project),
            enabled = !busy,
            modifier = Modifier.fillMaxWidth(),
        )
        if (!ToolForgeProtocol.validProject(project)) Text("Nur . oder relative Ordnernamen ohne .. erlaubt.", color = MaterialTheme.colorScheme.error)
        Button(
            onClick = {
                request {
                    val submitted = vm.autopilotRequest { base, token -> ToolForgeClient.create(base, token, project) }
                    selected = submitted.id
                    reload(submitted.id)
                }
            },
            enabled = !busy && jobs != null && policy?.paused == false && ToolForgeProtocol.validProject(project),
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Werkzeug-Audit anfordern") }
        OutlinedButton(onClick = { request { reload() } }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Werkzeugstatus aktualisieren") }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (error) Text("Serverantwort nicht bestätigt. Bitte Status erneut laden. Ein Auftrag könnte bereits angenommen sein.", color = MaterialTheme.colorScheme.error)
        when {
            jobs == null -> Text("Keine bestätigte Auftragsliste.", color = colors.mutedText)
            jobs!!.isEmpty() -> Text("Keine Werkzeug-Audits in der Serverliste.", color = colors.mutedText)
            else -> {
                Text("Letzte ${minOf(5, jobs!!.size)} Aufträge", fontWeight = FontWeight.SemiBold)
                jobs!!.take(5).forEach { job ->
                    OutlinedButton(
                        onClick = {
                            request {
                                selected = job.id
                                detail = null
                                detail = vm.autopilotRequest { base, token -> ToolForgeClient.detail(base, token, job.id) }
                            }
                        },
                        enabled = !busy,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column {
                            Text("${job.id.take(24)}…")
                            Text(forgeJobState(job.state), fontSize = 12.sp)
                        }
                    }
                }
            }
        }
        detail?.let { result ->
            HorizontalDivider(Modifier.padding(vertical = 8.dp))
            Text("Auftragsstatus: ${forgeJobState(result.job.state)}", fontWeight = FontWeight.Bold)
            val report = result.report
            if (report == null) {
                Text("Kein bestätigter Prüfbericht.", color = colors.mutedText)
            } else {
                Text(if (report.status == "OK") "Inventar-Bericht empfangen" else "Auditstatus: ${report.status}", fontWeight = FontWeight.SemiBold)
                Text("Installation: nicht ausgeführt", color = colors.mutedText)
                Text("Erkannte Stacks: ${report.stacks.joinToString(", ").ifEmpty { "keine" }}", color = colors.mutedText)
                if (report.truncated) Text("Scan begrenzt – Inventar nicht vollständig.", color = MaterialTheme.colorScheme.error)
                val required = report.tools.filter { it.required }
                Text("${required.count { it.status == "READY" }}/${required.size} benötigte Tools: Version verifiziert", color = colors.mutedText)
                Text("READY bestätigt nur die lokale Versionsabfrage, nicht den Build oder die Herkunft vom Hersteller.", fontSize = 12.sp)
                if (report.tools.size > required.size) OutlinedButton(
                    onClick = { showOptional = !showOptional }, modifier = Modifier.fillMaxWidth()
                ) { Text(if (showOptional) "Nur benötigte Tools anzeigen" else "Alle erkannten Tools anzeigen") }
                (if (showOptional) report.tools else required).forEach { tool ->
                    HorizontalDivider(Modifier.padding(vertical = 4.dp))
                    Text("${tool.id} · ${tool.status}", fontWeight = FontWeight.SemiBold)
                    tool.version?.let { Text("Version: $it") }
                    tool.fingerprint?.let { Text("Lokaler SHA-256: ${it.take(12)}…", fontSize = 12.sp, color = colors.mutedText) }
                    Text("Prüfung: ${tool.health} · Installation: ${tool.installation}", fontSize = 12.sp, color = colors.mutedText)
                }
            }
        }
    }
    confirmation?.let { snapshot ->
        AlertDialog(
            onDismissRequest = { confirmation = null },
            title = { Text(if (snapshot.paused) "Neue Infinity-Zuweisungen erlauben?" else "Neue Infinity-Zuweisungen pausieren?") },
            text = { Text("Globale Richtlinie für neue Infinity-Aufträge. Laufende Prozesse werden nicht beendet. Der Server prüft die erwartete Revision.") },
            confirmButton = {
                Button(onClick = {
                    confirmation = null
                    request {
                        val changed = vm.autopilotRequest { base, token -> ToolForgeClient.setPolicy(base, token, !snapshot.paused, snapshot.revision) }
                        policy = changed
                        reload()
                    }
                }, enabled = !busy && policy?.revision == snapshot.revision) { Text("Bestätigen") }
            },
            dismissButton = { TextButton(onClick = { confirmation = null }) { Text("Abbrechen") } },
        )
    }
}

private fun forgeJobState(state: String): String = when (state) {
    "QUEUED" -> "Wartet auf verfügbaren Werkzeug-Worker"
    "LEASED" -> "Zugewiesen"
    "RUNNING" -> "Läuft"
    "SUCCEEDED" -> "Worker-Bericht abgeschlossen"
    "FAILED" -> "Fehlgeschlagen"
    "CANCEL_REQUESTED" -> "Abbruch angefordert"
    "CANCELLED" -> "Abgebrochen"
    else -> "Unbestätigt"
}
