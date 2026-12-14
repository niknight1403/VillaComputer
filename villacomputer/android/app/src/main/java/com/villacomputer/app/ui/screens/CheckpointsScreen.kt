package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.CheckpointInfo
import com.villacomputer.app.model.EphemeralRunner
import com.villacomputer.app.model.EvaluationInfo
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors
import java.util.Locale

@Composable
fun CheckpointsScreen(
    checkpoints: List<CheckpointInfo>,
    evaluations: List<EvaluationInfo>,
    runners: List<EphemeralRunner>,
    onHandoffCheckpoint: (checkpointId: String, targetRunner: String) -> Unit,
) {
    val vc = LocalVillaColors.current
    var handoffDialogCheckpoint by remember { mutableStateOf<CheckpointInfo?>(null) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item { SectionHeader(title = "MODELL-CHECKPOINTS & ÜBERNAHME") }

        items(checkpoints, key = { it.id }) { ckpt ->
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ckpt.id, fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = vc.cyan, fontWeight = FontWeight.Bold)
                        Text(ckpt.modelName, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    }
                    StatusBadge(ckpt.handoffState)
                }
                Spacer(Modifier.height(8.dp))
                DetailRow("Job-ID", ckpt.jobId)
                DetailRow("Fortschritt", ckpt.stepLabel)
                DetailRow("Größe / Hash", String.format(Locale.GERMANY, "%.2f GB · %s", ckpt.sizeGb, ckpt.sha256Short))
                DetailRow("Speicherort", ckpt.storageLocation)
                DetailRow("Ziel-Runner", ckpt.targetRunner)
                DetailRow("Erstellt", formatRelativeDe(ckpt.createdAt))

                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = { handoffDialogCheckpoint = ckpt },
                    modifier = Modifier.fillMaxWidth().height(44.dp),
                ) {
                    Icon(Icons.Rounded.SwapHoriz, null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Checkpoint auf Runner übernehmen", fontWeight = FontWeight.Bold, fontSize = 12.sp)
                }
            }
        }

        item {
            Spacer(Modifier.height(4.dp))
            SectionHeader(title = "EVALUATION-STATUS & BENCHMARKS")
        }

        items(evaluations, key = { it.id }) { ev ->
            val deltaPrefix = if (ev.deltaPct >= 0) "+" else ""
            val deltaColor = if (ev.deltaPct >= 0) vc.green else vc.red
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ev.suiteName, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                        Text(ev.modelName, fontSize = 12.sp, color = vc.mutedText)
                    }
                    StatusBadge(ev.status)
                }
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        String.format(Locale.GERMANY, "Score: %.1f %%", ev.scorePct),
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp,
                        color = vc.cyan,
                    )
                    Text(
                        String.format(Locale.GERMANY, "Delta: %s%.1f %%", deltaPrefix, ev.deltaPct),
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 12.sp,
                        color = deltaColor,
                    )
                    Text(
                        "${ev.latencyMs} ms · ${formatRelativeDe(ev.evaluatedAt)}",
                        fontSize = 11.sp,
                        color = vc.mutedText,
                    )
                }
            }
        }
    }

    handoffDialogCheckpoint?.let { ckpt ->
        val candidates = (runners.map { it.runnerName } + listOf("win-ollama-rtx4090", "oracle-arm-01")).distinct()
        var target by remember { mutableStateOf(ckpt.targetRunner.ifBlank { candidates.first() }) }
        AlertDialog(
            onDismissRequest = { handoffDialogCheckpoint = null },
            title = { Text("Checkpoint übernehmen", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Ziel-Runner oder Node für ${ckpt.id} auswählen:", fontSize = 13.sp)
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        items(candidates) { c ->
                            FilterChip(
                                selected = target == c,
                                onClick = { target = c },
                                label = { Text(c, fontSize = 11.sp) },
                            )
                        }
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        onHandoffCheckpoint(ckpt.id, target)
                        handoffDialogCheckpoint = null
                    },
                ) {
                    Text("Übernahme starten")
                }
            },
            dismissButton = {
                TextButton(onClick = { handoffDialogCheckpoint = null }) { Text("Abbrechen") }
            },
        )
    }
}
