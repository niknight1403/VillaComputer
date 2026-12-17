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
import com.villacomputer.app.model.EphemeralRunner
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors

@Composable
fun RunnersScreen(
    runners: List<EphemeralRunner>,
    onRegisterRunner: (platform: String, name: String, gpuSpec: String, remainingMin: Int) -> Unit,
    onHeartbeat: (runnerId: String, action: String) -> Unit,
) {
    val vc = LocalVillaColors.current
    var showRegisterDialog by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Ephemeral-Runner-Pool", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text(
                            "Colab, Kaggle, Lightning AI & Hugging Face ZeroGPU/Spaces mit automatischer Übergabe.",
                            fontSize = 12.sp,
                            color = vc.mutedText,
                        )
                    }
                }
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = { showRegisterDialog = true },
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                ) {
                    Icon(Icons.Rounded.AddCircleOutline, null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Neuen Ephemeral-Runner registrieren", fontWeight = FontWeight.Bold)
                }
            }
        }

        items(runners, key = { it.id }) { runner ->
            val remHours = runner.remainingMinutes / 60
            val remMins = runner.remainingMinutes % 60
            val lowTime = runner.remainingMinutes < 90
            CompactCard(
                borderColor = if (lowTime) vc.amber.copy(alpha = 0.55f) else vc.border,
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(runner.platform, fontSize = 11.sp, color = vc.cyan, fontWeight = FontWeight.Bold)
                        Text(runner.runnerName, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                        Text(runner.gpuSpec, fontSize = 12.sp, color = vc.mutedText)
                    }
                    StatusBadge(runner.handoffStatus)
                }

                Spacer(Modifier.height(8.dp))
                MetricBar(
                    label = "Restlaufzeit · Heartbeat ${formatRelativeDe(runner.lastHeartbeatAt)}",
                    valueText = "${remHours}h ${remMins}m",
                    fraction = (runner.remainingMinutes / 480f).coerceIn(0.05f, 1f),
                    color = if (lowTime) vc.amber else vc.green,
                )

                Spacer(Modifier.height(8.dp))
                DetailRow("Aktiver Job", runner.activeJobId.ifBlank { "Standby" })
                DetailRow("Checkpoint", runner.checkpointId.ifBlank { "Keiner" })
                // Runner credentials are not part of the list or its accessibility tree.

                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = { onHeartbeat(runner.id, "heartbeat") },
                        modifier = Modifier.weight(1f).height(44.dp),
                    ) {
                        Icon(Icons.Rounded.Favorite, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Heartbeat", fontSize = 12.sp)
                    }
                    val nextAction = if (runner.handoffStatus == "ÜBERGABE_LÄUFT") "complete_handoff" else "prepare_handoff"
                    val nextLabel = if (runner.handoffStatus == "ÜBERGABE_LÄUFT") "Übergabe fertig" else "Übergabe"
                    FilledTonalButton(
                        onClick = { onHeartbeat(runner.id, nextAction) },
                        modifier = Modifier.weight(1f).height(44.dp),
                    ) {
                        Icon(Icons.Rounded.SwapHoriz, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text(nextLabel, fontSize = 12.sp)
                    }
                }
            }
        }
    }

    if (showRegisterDialog) {
        val platforms = listOf("Colab", "Kaggle", "Lightning AI", "Hugging Face ZeroGPU/Spaces")
        var platform by remember { mutableStateOf(platforms.first()) }
        var runnerName by remember { mutableStateOf("") }
        var gpuSpec by remember { mutableStateOf("Tesla T4 (15 GB)") }
        var minutesText by remember { mutableStateOf("240") }

        AlertDialog(
            onDismissRequest = { showRegisterDialog = false },
            title = { Text("Ephemeral-Runner registrieren", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Plattform", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        items(platforms) { p ->
                            FilterChip(
                                selected = platform == p,
                                onClick = {
                                    platform = p
                                    gpuSpec = when (p) {
                                        "Kaggle" -> "2x Tesla T4 (30 GB)"
                                        "Lightning AI" -> "NVIDIA L4 (24 GB)"
                                        "Hugging Face ZeroGPU/Spaces" -> "H200 Slice (70 GB)"
                                        else -> "Tesla T4 (15 GB)"
                                    }
                                },
                                label = { Text(p, fontSize = 11.sp) },
                            )
                        }
                    }
                    OutlinedTextField(
                        value = runnerName,
                        onValueChange = { runnerName = it },
                        label = { Text("Runner-Name (optional)") },
                        placeholder = { Text("z. B. colab-t4-session-12") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = gpuSpec,
                        onValueChange = { gpuSpec = it },
                        label = { Text("GPU / VRAM") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = minutesText,
                        onValueChange = { minutesText = it.filter { c -> c.isDigit() } },
                        label = { Text("Geplante Laufzeit (Minuten)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val mins = minutesText.toIntOrNull()?.coerceIn(15, 720) ?: 240
                        onRegisterRunner(platform, runnerName.trim(), gpuSpec.trim(), mins)
                        showRegisterDialog = false
                    },
                ) {
                    Text("Registrieren")
                }
            },
            dismissButton = {
                TextButton(onClick = { showRegisterDialog = false }) { Text("Abbrechen") }
            },
        )
    }
}
