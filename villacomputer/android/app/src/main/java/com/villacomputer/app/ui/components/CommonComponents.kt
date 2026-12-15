package com.villacomputer.app.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.Sync
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.AlertItem
import com.villacomputer.app.ui.theme.LocalVillaColors
import com.villacomputer.app.ui.theme.VillaSemanticColors
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

fun statusColor(status: String, colors: VillaSemanticColors): Color {
    return when (status.uppercase()) {
        "ONLINE", "AKTIV", "BEREIT", "BESTANDEN", "ABGESCHLOSSEN", "GESICHERT", "ÜBERNOMMEN", "CHECKPOINT_GESICHERT" -> colors.green
        "LÄUFT", "ÜBERGABE_LÄUFT", "BEREIT_FÜR_ÜBERGABE", "HOCH", "FALLBACK" -> colors.cyan
        "WARNUNG", "GEDROSSELT", "PAUSIERT", "WARTEND", "WARTUNG", "ÜBERGABE_BEREIT", "STANDBY", "NORMAL" -> colors.amber
        "FEHLER", "OFFLINE", "KRITISCH", "ABGEBROCHEN", "DEAKTIVIERT" -> colors.red
        else -> colors.mutedText
    }
}

fun formatRelativeDe(epochSec: Long): String {
    if (epochSec <= 0L) return "—"
    val diff = maxOf(0L, (System.currentTimeMillis() / 1000L) - epochSec)
    return when {
        diff < 5 -> "gerade eben"
        diff < 60 -> "vor ${diff}s"
        diff < 3600 -> "vor ${diff / 60}m"
        diff < 86400 -> "vor ${diff / 3600}h"
        else -> "vor ${diff / 86400}T"
    }
}

fun formatClockDe(epochSec: Long): String {
    if (epochSec <= 0L) return "--:--:--"
    val fmt = SimpleDateFormat("HH:mm:ss", Locale.GERMANY)
    return fmt.format(Date(epochSec * 1000L))
}

fun formatEuro(amount: Double): String = String.format(Locale.GERMANY, "%.2f €", amount)

@Composable
fun VcMonogramBadge(size: Dp = 32.dp) {
    val vc = LocalVillaColors.current
    Canvas(
        modifier = Modifier
            .size(size)
            .clip(RoundedCornerShape(8.dp))
            .background(Color(0xFF070B12))
    ) {
        val w = this.size.width
        val h = this.size.height
        val cyan = vc.cyan
        val darkCyan = Color(0xFF0E7490)

        // Network links
        drawLine(darkCyan, Offset(w * 0.22f, h * 0.30f), Offset(w * 0.40f, h * 0.72f), strokeWidth = w * 0.05f)
        drawLine(darkCyan, Offset(w * 0.56f, h * 0.30f), Offset(w * 0.78f, h * 0.32f), strokeWidth = w * 0.045f)
        drawLine(darkCyan, Offset(w * 0.40f, h * 0.72f), Offset(w * 0.78f, h * 0.68f), strokeWidth = w * 0.045f)

        // Stylized V
        val vPath = Path().apply {
            moveTo(w * 0.22f, h * 0.30f)
            lineTo(w * 0.40f, h * 0.72f)
            lineTo(w * 0.56f, h * 0.30f)
        }
        drawPath(vPath, color = cyan, style = Stroke(width = w * 0.09f, cap = StrokeCap.Round, join = StrokeJoin.Round))

        // Stylized C
        val cPath = Path().apply {
            moveTo(w * 0.80f, h * 0.34f)
            cubicTo(w * 0.68f, h * 0.27f, w * 0.59f, h * 0.38f, w * 0.60f, h * 0.51f)
            cubicTo(w * 0.59f, h * 0.64f, w * 0.68f, h * 0.74f, w * 0.80f, h * 0.68f)
        }
        drawPath(cPath, color = cyan, style = Stroke(width = w * 0.09f, cap = StrokeCap.Round, join = StrokeJoin.Round))

        // Glowing nodes
        val r = w * 0.065f
        drawCircle(Color(0xFF67E8F9), radius = r, center = Offset(w * 0.22f, h * 0.30f))
        drawCircle(cyan, radius = r, center = Offset(w * 0.40f, h * 0.72f))
        drawCircle(vc.green, radius = r * 0.9f, center = Offset(w * 0.80f, h * 0.34f))
        drawCircle(cyan, radius = r * 0.9f, center = Offset(w * 0.80f, h * 0.68f))
    }
}

@Composable
fun CompactCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    borderColor: Color? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val vc = LocalVillaColors.current
    val baseModifier = modifier.fillMaxWidth()
    val clickableModifier = if (onClick != null) baseModifier.clickable(onClick = onClick) else baseModifier
    Surface(
        modifier = clickableModifier,
        shape = RoundedCornerShape(14.dp),
        color = vc.graphiteSurface,
        border = BorderStroke(1.dp, borderColor ?: vc.border),
        tonalElevation = 0.dp,
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            content = content,
        )
    }
}

@Composable
fun StatusBadge(text: String, color: Color? = null) {
    val vc = LocalVillaColors.current
    val c = color ?: statusColor(text, vc)
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(c.copy(alpha = 0.14f))
            .padding(horizontal = 9.dp, vertical = 4.dp),
    ) {
        Box(
            modifier = Modifier
                .size(7.dp)
                .clip(CircleShape)
                .background(c)
        )
        Spacer(modifier = Modifier.width(6.dp))
        Text(
            text = text,
            color = c,
            fontSize = 11.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
fun MetricBar(
    label: String,
    valueText: String,
    fraction: Float,
    color: Color,
    modifier: Modifier = Modifier,
) {
    val vc = LocalVillaColors.current
    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(label, fontSize = 11.sp, color = vc.mutedText)
            Text(valueText, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace)
        }
        Spacer(modifier = Modifier.height(4.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp)
                .clip(RoundedCornerShape(50))
                .background(vc.graphiteElevated)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(fraction.coerceIn(0f, 1f))
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(50))
                    .background(color)
            )
        }
    }
}

@Composable
fun SparklineChart(
    values: List<Float>,
    color: Color,
    modifier: Modifier = Modifier,
    maxValue: Float = 100f,
) {
    val vc = LocalVillaColors.current
    Canvas(modifier = modifier) {
        if (values.size < 2) return@Canvas
        val w = size.width
        val h = size.height
        val safeMax = maxOf(1f, maxOf(maxValue, values.maxOrNull() ?: 100f))
        val stepX = w / (values.size - 1).coerceAtLeast(1)

        // Subtle baseline grid
        drawLine(vc.border, Offset(0f, h * 0.5f), Offset(w, h * 0.5f), strokeWidth = 1f)
        drawLine(vc.border, Offset(0f, h - 1f), Offset(w, h - 1f), strokeWidth = 1f)

        val linePath = Path()
        val fillPath = Path()
        values.forEachIndexed { idx, v ->
            val x = idx * stepX
            val y = h - (v.coerceIn(0f, safeMax) / safeMax) * (h * 0.85f) - h * 0.05f
            if (idx == 0) {
                linePath.moveTo(x, y)
                fillPath.moveTo(x, h)
                fillPath.lineTo(x, y)
            } else {
                linePath.lineTo(x, y)
                fillPath.lineTo(x, y)
            }
            if (idx == values.lastIndex) {
                fillPath.lineTo(x, h)
                fillPath.close()
            }
        }
        drawPath(fillPath, color = color.copy(alpha = 0.14f))
        drawPath(linePath, color = color, style = Stroke(width = 3.5f, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

@Composable
fun OfflineSyncBanner(
    isOnline: Boolean,
    pendingCount: Int,
    syncing: Boolean,
    onSyncClick: () -> Unit,
) {
    val vc = LocalVillaColors.current
    if (isOnline && pendingCount == 0) return

    val bannerColor = if (!isOnline) vc.amber else vc.cyan
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 4.dp),
        shape = RoundedCornerShape(12.dp),
        color = bannerColor.copy(alpha = 0.12f),
        border = BorderStroke(1.dp, bannerColor.copy(alpha = 0.45f)),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.weight(1f),
            ) {
                Icon(
                    imageVector = if (!isOnline) Icons.Rounded.CloudOff else Icons.Rounded.Sync,
                    contentDescription = null,
                    tint = bannerColor,
                    modifier = Modifier.size(18.dp),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = when {
                        !isOnline && pendingCount > 0 -> "Offline (SQLite-Cache) · $pendingCount Aktion(en) warten auf Sync"
                        !isOnline -> "Offline-Fallback aktiv (lokaler SQLite-Cache)"
                        else -> "$pendingCount lokale Aktion(en) bereit zum Synchronisieren"
                    },
                    fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurface,
                    fontWeight = FontWeight.Medium,
                )
            }
            TextButton(
                onClick = onSyncClick,
                enabled = !syncing,
                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
            ) {
                Text(if (syncing) "Sync läuft" else "Sync", color = bannerColor, fontWeight = FontWeight.Bold, fontSize = 12.sp)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AlertsBottomSheet(
    alerts: List<AlertItem>,
    onAcknowledge: (String) -> Unit,
    onAcknowledgeAll: () -> Unit,
    onDismiss: () -> Unit,
) {
    val vc = LocalVillaColors.current
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = vc.graphiteSurface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .padding(bottom = 24.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("System-Alarmierungen", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                if (alerts.any { it.acknowledged == 0 }) {
                    TextButton(onClick = onAcknowledgeAll) {
                        Text("Alle bestätigen", color = vc.cyan)
                    }
                }
            }
            Spacer(modifier = Modifier.height(8.dp))
            if (alerts.isEmpty()) {
                Text("Keine Alarmierungen vorhanden.", color = vc.mutedText, modifier = Modifier.padding(vertical = 20.dp))
            } else {
                LazyColumn(
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.heightIn(max = 420.dp),
                ) {
                    items(alerts, key = { it.id }) { alert ->
                        val c = statusColor(alert.severity, vc)
                        CompactCard(
                            borderColor = if (alert.acknowledged == 0) c.copy(alpha = 0.55f) else vc.border,
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                StatusBadge(alert.severity, c)
                                Text(
                                    "${alert.source} · ${formatRelativeDe(alert.createdAt)}",
                                    fontSize = 11.sp,
                                    color = vc.mutedText,
                                )
                            }
                            Spacer(modifier = Modifier.height(6.dp))
                            Text(alert.title, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(alert.message, fontSize = 12.sp, color = vc.mutedText)
                            if (alert.acknowledged == 0) {
                                Spacer(modifier = Modifier.height(8.dp))
                                OutlinedButton(
                                    onClick = { onAcknowledge(alert.id) },
                                    modifier = Modifier.height(40.dp),
                                ) {
                                    Icon(Icons.Rounded.CheckCircle, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Text("Bestätigen", fontSize = 12.sp)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun SectionHeader(title: String, actionLabel: String? = null, onAction: (() -> Unit)? = null) {
    val vc = LocalVillaColors.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = title,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            color = vc.mutedText,
        )
        if (actionLabel != null && onAction != null) {
            Text(
                text = actionLabel,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                color = vc.cyan,
                modifier = Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .clickable(onClick = onAction)
                    .padding(horizontal = 6.dp, vertical = 4.dp),
            )
        }
    }
}
