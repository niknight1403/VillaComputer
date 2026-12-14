package com.villacomputer.app.ui.screens

import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.ComputeNode
import com.villacomputer.app.model.TopologyLink
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.components.StatusBadge
import com.villacomputer.app.ui.components.statusColor
import com.villacomputer.app.ui.theme.LocalVillaColors
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin

private data class GraphNodePos(
    val id: String,
    val label: String,
    val sub: String,
    val status: String,
    val isHub: Boolean,
    val pos: Offset,
)

@Composable
fun TopologyScreen(
    nodes: List<ComputeNode>,
    links: List<TopologyLink>,
) {
    val vc = LocalVillaColors.current
    var selectedNodeId by remember { mutableStateOf("hetzner-master-01") }

    val infiniteTransition = rememberInfiniteTransition(label = "topoPulse")
    val pulseProgress by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(2200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "pulse",
    )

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
                    Column {
                        Text("Hybrid-Mesh-Topologie", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text("Tippen Sie auf einen Knoten für Tunnel- & Latenzdetails", fontSize = 11.sp, color = vc.mutedText)
                    }
                    StatusBadge("${links.size} Links", vc.cyan)
                }
                Spacer(Modifier.height(10.dp))

                var graphPositions by remember { mutableStateOf<List<GraphNodePos>>(emptyList()) }
                val textMeasurer = rememberTextMeasurer()
                val labelColor = MaterialTheme.colorScheme.onSurface

                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(330.dp),
                ) {
                    Canvas(
                        modifier = Modifier
                            .fillMaxSize()
                            .pointerInput(graphPositions) {
                                detectTapGestures { tap ->
                                    val hit = graphPositions.minByOrNull { hypot(it.pos.x - tap.x, it.pos.y - tap.y) }
                                    if (hit != null && hypot(hit.pos.x - tap.x, hit.pos.y - tap.y) < 90f) {
                                        selectedNodeId = hit.id
                                    }
                                }
                            },
                    ) {
                        val cx = size.width / 2f
                        val cy = size.height / 2f
                        val radius = minOf(size.width, size.height) * 0.36f

                        val master = nodes.firstOrNull { it.type == "HETZNER_MASTER" }
                        val satellites = nodes.filter { it.type != "HETZNER_MASTER" }

                        val calculated = mutableListOf<GraphNodePos>()
                        calculated.add(
                            GraphNodePos(
                                id = master?.id ?: "hetzner-master-01",
                                label = "Hetzner-Master",
                                sub = "Control Plane",
                                status = master?.status ?: "ONLINE",
                                isHub = true,
                                pos = Offset(cx, cy),
                            )
                        )

                        val totalSatellites = satellites.size + 1 // +1 for API Cascade Gateway
                        satellites.forEachIndexed { idx, n ->
                            val angle = -PI / 2.0 + (2.0 * PI * idx / totalSatellites)
                            val px = cx + (cos(angle) * radius).toFloat()
                            val py = cy + (sin(angle) * radius).toFloat()
                            val shortName = when {
                                n.id.contains("oracle") -> "Oracle-ARM"
                                n.id.contains("win") -> "Win-Ollama"
                                n.id.contains("colab") -> "Colab-T4"
                                n.id.contains("kaggle") -> "Kaggle-2xT4"
                                n.id.contains("hf") -> "HF-ZeroGPU"
                                else -> n.id.take(12)
                            }
                            calculated.add(GraphNodePos(n.id, shortName, n.ipAddress, n.status, false, Offset(px, py)))
                        }
                        // API Cascade gateway node
                        val gwAngle = -PI / 2.0 + (2.0 * PI * satellites.size / totalSatellites)
                        calculated.add(
                            GraphNodePos(
                                id = "cascade-gateway",
                                label = "API-Cascade",
                                sub = "Free-Route-Hunter",
                                status = "AKTIV",
                                isHub = false,
                                pos = Offset(cx + (cos(gwAngle) * radius).toFloat(), cy + (sin(gwAngle) * radius).toFloat()),
                            )
                        )
                        graphPositions = calculated

                        val posMap = calculated.associateBy { it.id }

                        // Subtle orbit ring
                        drawCircle(
                            color = vc.border.copy(alpha = 0.6f),
                            radius = radius,
                            center = Offset(cx, cy),
                            style = Stroke(width = 2f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 10f))),
                        )

                        // Draw links
                        links.forEach { link ->
                            val from = posMap[link.sourceId]?.pos ?: Offset(cx, cy)
                            val to = posMap[link.targetId]?.pos ?: return@forEach
                            val lineColor = statusColor(link.status, vc)
                            val isSelected = selectedNodeId == link.targetId || selectedNodeId == link.sourceId
                            drawLine(
                                color = lineColor.copy(alpha = if (isSelected) 0.95f else 0.55f),
                                start = from,
                                end = to,
                                strokeWidth = if (isSelected) 5.5f else 3f,
                            )
                            // Animated packet pulse dot
                            val px = from.x + (to.x - from.x) * pulseProgress
                            val py = from.y + (to.y - from.y) * pulseProgress
                            drawCircle(color = vc.cyan, radius = 5.5f, center = Offset(px, py))
                        }

                        // Draw nodes + labels
                        calculated.forEach { gNode ->
                            val c = statusColor(gNode.status, vc)
                            val isSelected = gNode.id == selectedNodeId
                            val r = if (gNode.isHub) 34f else 24f
                            if (isSelected) {
                                drawCircle(color = vc.cyan.copy(alpha = 0.25f), radius = r + 11f, center = gNode.pos)
                            }
                            drawCircle(color = vc.graphiteElevated, radius = r, center = gNode.pos)
                            drawCircle(color = c, radius = r, center = gNode.pos, style = Stroke(width = if (isSelected) 5f else 3f))
                            drawCircle(color = c, radius = 7f, center = gNode.pos)

                            val measured = textMeasurer.measure(
                                text = gNode.label,
                                style = TextStyle(
                                    color = if (isSelected) vc.cyan else labelColor,
                                    fontSize = 10.sp,
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                ),
                            )
                            val labelX = (gNode.pos.x - measured.size.width / 2f)
                                .coerceIn(4f, (size.width - measured.size.width - 4f).coerceAtLeast(4f))
                            val labelY = (gNode.pos.y + r + 4f)
                                .coerceAtMost((size.height - measured.size.height - 2f).coerceAtLeast(0f))
                            drawText(
                                textLayoutResult = measured,
                                topLeft = Offset(labelX, labelY),
                            )
                        }
                    }

                    // Overlay crisp labels positioned nicely in BoxWithConstraints-free layout:
                    // Legend bar at bottom-left
                }

                // Interactive node chips for exact 1-tap accessibility & screen-reader clarity
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    val quickIds = listOf(
                        "hetzner-master-01" to "Master",
                        "oracle-arm-01" to "Oracle",
                        "win-ollama-rtx4090" to "Ollama",
                        "colab-t4-ephemeral" to "Colab",
                        "cascade-gateway" to "Cascade",
                    )
                    quickIds.forEach { (id, lbl) ->
                        val active = selectedNodeId == id
                        androidx.compose.material3.FilterChip(
                            selected = active,
                            onClick = { selectedNodeId = id },
                            label = { Text(lbl, fontSize = 11.sp) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }
        }

        // Selected node / link inspection card
        item {
            val selectedNode = nodes.firstOrNull { it.id == selectedNodeId }
            val connectedLinks = links.filter { it.sourceId == selectedNodeId || it.targetId == selectedNodeId }

            CompactCard(borderColor = vc.cyan.copy(alpha = 0.5f)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = selectedNode?.name ?: "API-Cascade Gateway (Free-Route-Hunter)",
                        fontWeight = FontWeight.Bold,
                        fontSize = 14.sp,
                    )
                    StatusBadge(selectedNode?.status ?: "AKTIV")
                }
                Spacer(Modifier.height(6.dp))
                if (selectedNode != null) {
                    DetailRow("Region / IP", "${selectedNode.region} · ${selectedNode.ipAddress}")
                    DetailRow("Agent", "${selectedNode.agentName} (${selectedNode.agentStatus})")
                    DetailRow("Auslastung", "CPU ${selectedNode.cpuPct}% · GPU ${selectedNode.gpuPct}%")
                } else {
                    DetailRow("Protokoll", "HTTPS TLS 1.3 + Bearer")
                    DetailRow("Provider-Pool", "Groq · Cerebras · Gemini · OpenRouter · HF")
                }
                if (connectedLinks.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Text("Verbundene Tunnel (${connectedLinks.size})", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = vc.cyan)
                    connectedLinks.forEach { lk ->
                        Text(
                            "• ${lk.sourceId} ↔ ${lk.targetId}: ${lk.protocol} (${lk.latencyMs} ms, ${lk.bandwidthMbps} Mbit/s, ${lk.encryption})",
                            fontSize = 11.sp,
                            fontFamily = FontFamily.Monospace,
                            color = vc.mutedText,
                            modifier = Modifier.padding(top = 3.dp),
                        )
                    }
                }
            }
        }

        items(links, key = { it.id }) { lk ->
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("${lk.sourceId} → ${lk.targetId}", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        Text("${lk.protocol} · ${lk.encryption}", fontSize = 11.sp, color = vc.mutedText)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        StatusBadge(lk.status)
                        Spacer(Modifier.height(4.dp))
                        Text("${lk.latencyMs} ms · ${lk.bandwidthMbps} Mbit/s", fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = vc.cyan)
                    }
                }
            }
        }
    }
}
