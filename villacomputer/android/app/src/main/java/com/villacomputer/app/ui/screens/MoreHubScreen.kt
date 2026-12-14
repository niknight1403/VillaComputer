package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.AltRoute
import androidx.compose.material.icons.automirrored.rounded.FactCheck
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.ui.SubModule
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.components.StatusBadge
import com.villacomputer.app.ui.theme.LocalVillaColors

private data class ModuleMenuItem(
    val module: SubModule,
    val icon: ImageVector,
    val badgeText: String,
    val badgeColorType: String,
)

@Composable
fun MoreHubScreen(
    ui: VillaUiState,
    onOpenSubModule: (SubModule) -> Unit,
) {
    val vc = LocalVillaColors.current
    val activeProviders = ui.state.cascadeProviders.count { it.enabled == 1 }
    val activeTunnels = ui.state.tunnels.count { it.status == "AKTIV" }

    val items = listOf(
        ModuleMenuItem(SubModule.TOPOLOGY, Icons.Rounded.AccountTree, "${ui.state.topologyLinks.size} Links", "ONLINE"),
        ModuleMenuItem(SubModule.CASCADE, Icons.AutoMirrored.Rounded.AltRoute, "$activeProviders/5 Aktiv", "LÄUFT"),
        ModuleMenuItem(SubModule.RUNNERS, Icons.Rounded.Memory, "${ui.state.ephemeralRunners.size} Runner", "LÄUFT"),
        ModuleMenuItem(SubModule.TUNNELS, Icons.Rounded.VpnKey, "$activeTunnels Sicher", "ONLINE"),
        ModuleMenuItem(SubModule.CHECKPOINTS, Icons.AutoMirrored.Rounded.FactCheck, "${ui.state.checkpoints.size} Ckpt", "ONLINE"),
        ModuleMenuItem(SubModule.AUTOPILOT, Icons.Rounded.Speed, "Audit", "NEUTRAL"),
        ModuleMenuItem(SubModule.SETTINGS, Icons.Rounded.Settings, if (ui.settings.darkTheme) "Dark OLED" else "Hell", "LÄUFT"),
    )

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            CompactCard {
                Text("VillaCompute Infrastruktur-Module", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                Spacer(Modifier.height(4.dp))
                Text(
                    "Topologie, Free-Route-Hunter Cascade, Ephemeral-Runner, verschlüsselte Tunnel, Checkpoints & Einstellungen.",
                    fontSize = 12.sp,
                    color = vc.mutedText,
                )
            }
        }
        items(items) { item ->
            CompactCard(onClick = { onOpenSubModule(item.module) }) {
                Row(
                    modifier = Modifier.fillMaxWidth().defaultMinSize(minHeight = 48.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
                        Icon(item.icon, null, tint = vc.cyan, modifier = Modifier.size(26.dp))
                        Spacer(Modifier.width(12.dp))
                        Column {
                            Text(item.module.title, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                            Text(item.module.subtitle, fontSize = 12.sp, color = vc.mutedText)
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        StatusBadge(item.badgeText, if (item.badgeColorType == "ONLINE") vc.green else vc.cyan)
                        Icon(Icons.Rounded.ChevronRight, null, tint = vc.mutedText)
                    }
                }
            }
        }
    }
}
