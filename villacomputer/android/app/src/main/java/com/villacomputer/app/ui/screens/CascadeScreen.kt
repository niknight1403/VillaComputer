package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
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
import com.villacomputer.app.model.CascadeProvider
import com.villacomputer.app.model.RoutingRule
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors

@Composable
fun CascadeScreen(
    providers: List<CascadeProvider>,
    rules: List<RoutingRule>,
    cascadeTrace: List<String>,
    onDismissTrace: () -> Unit,
    onTestCascade: () -> Unit,
    onUpdateProvider: (providerId: String, enabled: Boolean, priority: Int, model: String) -> Unit,
    onToggleRule: (ruleId: String, enabled: Boolean) -> Unit,
) {
    val vc = LocalVillaColors.current
    var editingProvider by remember { mutableStateOf<CascadeProvider?>(null) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            CompactCard(borderColor = vc.cyan.copy(alpha = 0.45f)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Free-Route-Hunter Cascade", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text(
                            "Automatischer Zero-Cost-Fallback über OpenRouter, Groq, Cerebras, Gemini & Hugging Face.",
                            fontSize = 12.sp,
                            color = vc.mutedText,
                        )
                    }
                }
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = onTestCascade,
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                ) {
                    Icon(Icons.Rounded.PlayCircle, null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Fallback-Cascade jetzt testen", fontWeight = FontWeight.Bold)
                }

                if (cascadeTrace.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Surface(
                        color = vc.graphiteElevated,
                        shape = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(modifier = Modifier.padding(10.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text("Cascade-Testprotokoll", fontWeight = FontWeight.Bold, fontSize = 12.sp, color = vc.cyan)
                                TextButton(onClick = onDismissTrace, contentPadding = PaddingValues(0.dp)) {
                                    Text("Schließen", fontSize = 11.sp)
                                }
                            }
                            cascadeTrace.forEach { step ->
                                Text("→ $step", fontSize = 11.sp, fontFamily = FontFamily.Monospace, modifier = Modifier.padding(top = 3.dp))
                            }
                        }
                    }
                }
            }
        }

        item { SectionHeader(title = "PROVIDER-REIHENFOLGE & MODELLE") }

        items(providers.sortedBy { it.priority }, key = { it.id }) { p ->
            val quotaFrac = if (p.quotaLimit > 0) p.quotaUsed.toFloat() / p.quotaLimit.toFloat() else 0f
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StatusBadge("#${p.priority}", vc.cyan)
                        Column {
                            Text(p.name, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                            Text(p.defaultModel, fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = vc.mutedText)
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        StatusBadge(p.status)
                        Switch(
                            checked = p.enabled == 1,
                            onCheckedChange = { checked ->
                                onUpdateProvider(p.id, checked, p.priority, p.defaultModel)
                            },
                        )
                    }
                }
                Spacer(Modifier.height(8.dp))
                MetricBar(
                    label = "Tages-Quota · Latenz ${p.latencyMs} ms",
                    valueText = "${p.quotaUsed} / ${p.quotaLimit}",
                    fraction = quotaFrac,
                    color = if (quotaFrac > 0.9f) vc.amber else vc.green,
                )
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilledTonalIconButton(
                            onClick = {
                                if (p.priority > 1) onUpdateProvider(p.id, p.enabled == 1, p.priority - 1, p.defaultModel)
                            },
                            modifier = Modifier.size(40.dp),
                        ) {
                            Icon(Icons.Rounded.ArrowUpward, "Priorität hoch", modifier = Modifier.size(18.dp))
                        }
                        FilledTonalIconButton(
                            onClick = {
                                onUpdateProvider(p.id, p.enabled == 1, p.priority + 1, p.defaultModel)
                            },
                            modifier = Modifier.size(40.dp),
                        ) {
                            Icon(Icons.Rounded.ArrowDownward, "Priorität runter", modifier = Modifier.size(18.dp))
                        }
                    }
                    OutlinedButton(
                        onClick = { editingProvider = p },
                        modifier = Modifier.height(40.dp),
                    ) {
                        Icon(Icons.Rounded.Tune, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Route / Modell", fontSize = 12.sp)
                    }
                }
            }
        }

        item { SectionHeader(title = "ROUTING-REGELN (AUTO-FALLBACK)") }

        items(rules, key = { it.id }) { r ->
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(r.name, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                        Spacer(Modifier.height(2.dp))
                        Text("Wenn: ${r.conditionText}", fontSize = 11.sp, color = vc.mutedText)
                        Text("Dann: ${r.targetAction}", fontSize = 11.sp, color = vc.cyan)
                    }
                    Switch(
                        checked = r.enabled == 1,
                        onCheckedChange = { checked -> onToggleRule(r.id, checked) },
                    )
                }
            }
        }
    }

    editingProvider?.let { p ->
        var modelText by remember { mutableStateOf(p.defaultModel) }
        var prioText by remember { mutableStateOf(p.priority.toString()) }
        AlertDialog(
            onDismissRequest = { editingProvider = null },
            title = { Text("${p.name} konfigurieren", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = modelText,
                        onValueChange = { modelText = it },
                        label = { Text("Standard-Modell / Route") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = prioText,
                        onValueChange = { prioText = it.filter { ch -> ch.isDigit() } },
                        label = { Text("Cascade-Priorität (1 = zuerst)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val prio = prioText.toIntOrNull()?.coerceIn(1, 20) ?: p.priority
                        onUpdateProvider(p.id, p.enabled == 1, prio, modelText.trim().ifBlank { p.defaultModel })
                        editingProvider = null
                    },
                ) {
                    Text("Speichern")
                }
            },
            dismissButton = {
                TextButton(onClick = { editingProvider = null }) { Text("Abbrechen") }
            },
        )
    }
}
