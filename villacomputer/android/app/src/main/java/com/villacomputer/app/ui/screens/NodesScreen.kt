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
import com.villacomputer.app.model.ComputeNode
import com.villacomputer.app.ui.components.*
import com.villacomputer.app.ui.theme.LocalVillaColors
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NodesScreen(
    nodes: List<ComputeNode>,
    onNodeAction: (String, String) -> Unit,
    onViewLogs: (String) -> Unit,
) {
    val vc = LocalVillaColors.current
    var filter by remember { mutableStateOf("ALLE") }
    var selectedNode by remember { mutableStateOf<ComputeNode?>(null) }

    val filters = listOf(
        "ALLE" to "Alle (${nodes.size})",
        "HETZNER_MASTER" to "Hetzner-Master",
        "ORACLE_WORKER" to "Oracle-Worker",
        "WINDOWS_OLLAMA" to "Windows-Ollama",
        "EPHEMERAL_RUNNER" to "Ephemeral",
    )

    val filtered = remember(nodes, filter) {
        if (filter == "ALLE") nodes else nodes.filter { it.type == filter }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        LazyRow(
            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(filters) { (key, label) ->
                FilterChip(
                    selected = filter == key,
                    onClick = { filter = key },
                    label = { Text(label, fontSize = 12.sp) },
                    modifier = Modifier.height(40.dp),
                )
            }
        }

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(filtered, key = { it.id }) { node ->
                NodeCard(node = node, onClick = { selectedNode = node })
            }
            item { Spacer(Modifier.height(12.dp)) }
        }
    }

    selectedNode?.let { current ->
        val latest = nodes.firstOrNull { it.id == current.id } ?: current
        ModalBottomSheet(
            onDismissRequest = { selectedNode = null },
            containerColor = vc.graphiteSurface,
        ) {
            NodeDetailSheetContent(
                node = latest,
                onAction = { action -> onNodeAction(latest.id, action) },
                onViewLogs = {
                    selectedNode = null
                    onViewLogs(latest.id)
                },
            )
        }
    }
}

@Composable
private fun NodeCard(node: ComputeNode, onClick: () -> Unit) {
    val vc = LocalVillaColors.current
    val stColor = statusColor(node.status, vc)
    CompactCard(onClick = onClick) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(node.name, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                Text(node.role, fontSize = 11.sp, color = vc.mutedText)
            }
            Spacer(Modifier.width(8.dp))
            StatusBadge(node.status, stColor)
        }

        Spacer(Modifier.height(10.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            MetricBar(
                label = "CPU",
                valueText = "${node.cpuPct} %",
                fraction = node.cpuPct / 100f,
                color = if (node.cpuPct > 85) vc.amber else vc.cyan,
                modifier = Modifier.weight(1f),
            )
            MetricBar(
                label = "RAM",
                valueText = String.format(Locale.GERMANY, "%.1f/%.0f GB", node.ramUsedGb, node.ramTotalGb),
                fraction = if (node.ramTotalGb > 0) (node.ramUsedGb / node.ramTotalGb).toFloat() else 0f,
                color = vc.green,
                modifier = Modifier.weight(1f),
            )
        }

        if (node.vramTotalGb > 0.0) {
            Spacer(Modifier.height(8.dp))
            MetricBar(
                label = "GPU (${node.gpuName}) · ${node.gpuPct} %",
                valueText = String.format(Locale.GERMANY, "%.1f/%.0f GB VRAM", node.vramUsedGb, node.vramTotalGb),
                fraction = (node.vramUsedGb / node.vramTotalGb).toFloat(),
                color = if (node.gpuPct > 85) vc.amber else vc.cyan,
            )
        }

        Spacer(Modifier.height(10.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "${node.region} · ${node.ipAddress}",
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
                color = vc.mutedText,
            )
            Text(
                "${node.tempC} °C · ${formatRelativeDe(node.lastHeartbeatAt)}",
                fontSize = 11.sp,
                color = vc.mutedText,
            )
        }
    }
}

@Composable
private fun NodeDetailSheetContent(
    node: ComputeNode,
    onAction: (String) -> Unit,
    onViewLogs: () -> Unit,
) {
    val vc = LocalVillaColors.current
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
                Text(node.name, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Text("${node.id} · ${node.region}", fontSize = 12.sp, color = vc.mutedText, fontFamily = FontFamily.Monospace)
            }
            StatusBadge(node.status)
        }

        CompactCard {
            DetailRow("Rolle", node.role)
            DetailRow("IP / Tunnel", node.ipAddress)
            DetailRow("Agent", "${node.agentName} (${node.agentStatus})")
            DetailRow("GPU / Beschleuniger", node.gpuName)
            DetailRow("Uptime", node.uptimeLabel)
            DetailRow("Temperatur", "${node.tempC} °C")
            DetailRow("Letzter Heartbeat", formatRelativeDe(node.lastHeartbeatAt))
            DetailRow("Wartungsmodus", if (node.maintenanceMode == 1) "Aktiv" else "Aus")
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Button(
                onClick = { onAction("heartbeat") },
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Rounded.Favorite, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Heartbeat", fontSize = 12.sp)
            }
            OutlinedButton(
                onClick = { onAction("maintenance_toggle") },
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Rounded.Build, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text(if (node.maintenanceMode == 1) "Online" else "Wartung", fontSize = 12.sp)
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedButton(
                onClick = { onAction("restart") },
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Rounded.RestartAlt, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Agent-Neustart", fontSize = 12.sp)
            }
            FilledTonalButton(
                onClick = onViewLogs,
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Rounded.Terminal, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Node-Logs", fontSize = 12.sp)
            }
        }
    }
}

@Composable
fun DetailRow(label: String, value: String) {
    val vc = LocalVillaColors.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, fontSize = 12.sp, color = vc.mutedText)
        Text(value, fontSize = 12.sp, fontWeight = FontWeight.Medium)
    }
}
