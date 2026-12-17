package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.ComputeJob
import com.villacomputer.app.model.ComputeNode
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobsScreen(
    jobs: List<ComputeJob>,
    nodes: List<ComputeNode>,
    onJobAction: (String, String) -> Unit,
    onCreateJob: (title: String, jobType: String, priority: String, nodeId: String, routeLabel: String, checkpoint: Boolean) -> Unit,
    onHandoffCheckpoint: (String, String) -> Unit,
) {
    val vc = LocalVillaColors.current
    var statusFilter by remember { mutableStateOf("ALLE") }
    var selectedJobId by remember { mutableStateOf<String?>(null) }
    var showCreateDialog by remember { mutableStateOf(false) }

    val filters = listOf(
        "ALLE" to "Alle (${jobs.size})",
        "LÄUFT" to "Läuft",
        "WARTEND_PAUSIERT" to "Wartend/Pausiert",
        "FEHLER" to "Fehler",
        "ABGESCHLOSSEN" to "Fertig",
    )

    val filtered = remember(jobs, statusFilter) {
        when (statusFilter) {
            "ALLE" -> jobs
            "WARTEND_PAUSIERT" -> jobs.filter { it.status == "WARTEND" || it.status == "PAUSIERT" }
            else -> jobs.filter { it.status == statusFilter }
        }
    }

    Box(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.fillMaxSize()) {
            LazyRow(
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(filters) { (key, label) ->
                    FilterChip(
                        selected = statusFilter == key,
                        onClick = { statusFilter = key },
                        label = { Text(label, fontSize = 12.sp) },
                        modifier = Modifier.height(40.dp),
                    )
                }
            }

            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 84.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(filtered, key = { it.id }) { job ->
                    JobQueueCard(
                        job = job,
                        onClick = { selectedJobId = job.id },
                        onAction = { act -> onJobAction(job.id, act) },
                    )
                }
            }
        }

        ExtendedFloatingActionButton(
            onClick = { showCreateDialog = true },
            containerColor = vc.cyan,
            contentColor = MaterialTheme.colorScheme.onPrimary,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp),
        ) {
            Icon(Icons.Rounded.Add, null)
            Spacer(Modifier.width(6.dp))
            Text("Neuer Job", fontWeight = FontWeight.Bold)
        }
    }

    selectedJobId?.let { jobId ->
        ModalBottomSheet(
            onDismissRequest = { selectedJobId = null },
            containerColor = vc.graphiteSurface,
        ) {
            SelectedJobContent(jobs, jobId, onJobAction, onHandoffCheckpoint)
        }
    }

    if (showCreateDialog) {
        CreateJobDialog(
            nodes = nodes,
            onDismiss = { showCreateDialog = false },
            onSubmit = { title, type, prio, nodeId, route, ckpt ->
                onCreateJob(title, type, prio, nodeId, route, ckpt)
                showCreateDialog = false
            },
        )
    }
}

@Composable
internal fun SelectedJobContent(
    jobs: List<ComputeJob>,
    jobId: String,
    onJobAction: (String, String) -> Unit,
    onHandoffCheckpoint: (String, String) -> Unit,
) {
    val latest = jobs.firstOrNull { it.id == jobId }
    val vc = LocalVillaColors.current
    if (latest == null) {
        Text(
            "Dieser Job ist in der aktuellen Auftragsliste nicht mehr verfügbar.",
            modifier = Modifier.fillMaxWidth().padding(16.dp),
        )
        return
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp)
            .padding(bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(latest.title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Text("${latest.id} · ${latest.jobType}", fontSize = 12.sp, color = vc.mutedText, fontFamily = FontFamily.Monospace)
            }
            StatusBadge(latest.status)
        }
        CompactCard {
            DetailRow("Priorität", latest.priority)
            DetailRow("Ziel-Node", latest.nodeId)
            DetailRow("Route / Modell", latest.routeLabel)
            DetailRow("Fortschritt", "${latest.progressPct} %")
            DetailRow("Kosten", formatEuro(latest.costEur))
            DetailRow("Checkpoint", latest.checkpointId.ifBlank { "Keiner" })
            DetailRow("Aktualisiert", formatRelativeDe(latest.updatedAt))
        }
        if (latest.detailNote.isNotBlank()) {
            Text(latest.detailNote, fontSize = 12.sp, color = vc.mutedText)
        }
        if (latest.checkpointId.isNotBlank()) {
            OutlinedButton(
                onClick = {
                    onHandoffCheckpoint(latest.checkpointId, "lightning-l4-02")
                },
                modifier = Modifier.fillMaxWidth().height(48.dp),
            ) {
                Icon(Icons.Rounded.SwapHoriz, null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("Checkpoint ${latest.checkpointId} übernehmen")
            }
        }
        JobControlButtons(job = latest, onAction = { act -> onJobAction(latest.id, act) })
    }
}

@Composable
private fun JobQueueCard(
    job: ComputeJob,
    onClick: () -> Unit,
    onAction: (String) -> Unit,
) {
    val vc = LocalVillaColors.current
    CompactCard(onClick = onClick) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(job.id, fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = vc.cyan)
                StatusBadge(job.priority)
            }
            StatusBadge(job.status)
        }
        Spacer(Modifier.height(6.dp))
        Text(job.title, fontWeight = FontWeight.Bold, fontSize = 14.sp)
        Spacer(Modifier.height(4.dp))
        Text("${job.nodeId} · ${job.routeLabel}", fontSize = 12.sp, color = vc.mutedText)
        Spacer(Modifier.height(8.dp))
        MetricBar(
            label = "Fortschritt · Kosten ${formatEuro(job.costEur)}",
            valueText = "${job.progressPct} %",
            fraction = job.progressPct / 100f,
            color = statusColor(job.status, vc),
        )
        Spacer(Modifier.height(10.dp))
        JobControlButtons(job = job, onAction = onAction)
    }
}

@Composable
private fun JobControlButtons(job: ComputeJob, onAction: (String) -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        when (job.status) {
            "LÄUFT" -> {
                OutlinedButton(
                    onClick = { onAction("pause") },
                    modifier = Modifier.weight(1f).height(44.dp),
                ) {
                    Icon(Icons.Rounded.Pause, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Pausieren", fontSize = 12.sp)
                }
                OutlinedButton(
                    onClick = { onAction("cancel") },
                    modifier = Modifier.weight(1f).height(44.dp),
                ) {
                    Icon(Icons.Rounded.Stop, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Abbrechen", fontSize = 12.sp)
                }
            }
            "PAUSIERT", "WARTEND" -> {
                Button(
                    onClick = { onAction("resume") },
                    modifier = Modifier.weight(1f).height(44.dp),
                ) {
                    Icon(Icons.Rounded.PlayArrow, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Fortsetzen", fontSize = 12.sp)
                }
                OutlinedButton(
                    onClick = { onAction("cancel") },
                    modifier = Modifier.weight(1f).height(44.dp),
                ) {
                    Icon(Icons.Rounded.Stop, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Abbrechen", fontSize = 12.sp)
                }
            }
            else -> {
                FilledTonalButton(
                    onClick = { onAction("retry") },
                    modifier = Modifier.fillMaxWidth().height(44.dp),
                ) {
                    Icon(Icons.Rounded.Replay, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Retry (Erneut starten)", fontSize = 12.sp)
                }
            }
        }
    }
}

@Composable
private fun CreateJobDialog(
    nodes: List<ComputeNode>,
    onDismiss: () -> Unit,
    onSubmit: (String, String, String, String, String, Boolean) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var jobType by remember { mutableStateOf("CASCADE_API") }
    var priority by remember { mutableStateOf("HOCH") }
    var nodeId by remember { mutableStateOf(nodes.firstOrNull()?.id ?: "hetzner-master-01") }
    var routeLabel by remember { mutableStateOf("Groq → Cerebras Cascade") }
    var checkpointEnabled by remember { mutableStateOf(true) }

    val types = listOf("CASCADE_API", "GPU_TRAINING", "CPU_BATCH", "EVALUATION")
    val priorities = listOf("KRITISCH", "HOCH", "NORMAL", "NIEDRIG")

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Neuen Compute-Job starten", fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    label = { Text("Job-Bezeichnung") },
                    placeholder = { Text("z. B. Fine-Tune Llama-3.1-8B DE") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text("Job-Typ", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(types) { t ->
                        FilterChip(
                            selected = jobType == t,
                            onClick = { jobType = t },
                            label = { Text(t, fontSize = 11.sp) },
                        )
                    }
                }
                Text("Priorität", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(priorities) { p ->
                        FilterChip(
                            selected = priority == p,
                            onClick = { priority = p },
                            label = { Text(p, fontSize = 11.sp) },
                        )
                    }
                }
                Text("Ziel-Node", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(nodes) { n ->
                        FilterChip(
                            selected = nodeId == n.id,
                            onClick = { nodeId = n.id },
                            label = { Text(n.id, fontSize = 11.sp) },
                        )
                    }
                }
                OutlinedTextField(
                    value = routeLabel,
                    onValueChange = { routeLabel = it },
                    label = { Text("Modell / Route") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Auto-Checkpoint aktivieren", fontSize = 13.sp)
                    Switch(checked = checkpointEnabled, onCheckedChange = { checkpointEnabled = it })
                }
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    val clean = title.trim().ifBlank { "Ad-hoc Compute-Job" }
                    onSubmit(clean, jobType, priority, nodeId, routeLabel.ifBlank { "Auto-Cascade" }, checkpointEnabled)
                },
            ) {
                Text("Starten")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Abbrechen") }
        },
    )
}
