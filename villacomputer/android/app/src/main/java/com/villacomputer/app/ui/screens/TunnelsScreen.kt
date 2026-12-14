package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Key
import androidx.compose.material.icons.rounded.NetworkCheck
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.TunnelInfo
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.components.StatusBadge
import com.villacomputer.app.ui.components.formatRelativeDe
import com.villacomputer.app.ui.theme.LocalVillaColors
import java.util.Locale

@Composable
fun TunnelsScreen(
    tunnels: List<TunnelInfo>,
    onTunnelAction: (tunnelId: String, action: String) -> Unit,
) {
    val vc = LocalVillaColors.current

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            CompactCard(borderColor = vc.green.copy(alpha = 0.4f)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.VerifiedUser, null, tint = vc.green, modifier = Modifier.size(22.dp))
                        Spacer(Modifier.width(10.dp))
                        Column {
                            Text("Verschlüsselte Worker-Tunnel", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                            Text("WireGuard Mesh · Reverse-SSH · TLS 1.3 mTLS", fontSize = 12.sp, color = vc.mutedText)
                        }
                    }
                    StatusBadge("${tunnels.count { it.status == "AKTIV" }}/${tunnels.size} Aktiv", vc.green)
                }
            }
        }

        items(tunnels, key = { it.id }) { tun ->
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(tun.protocol, fontSize = 11.sp, color = vc.cyan, fontWeight = FontWeight.Bold)
                        Text(tun.name, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    }
                    StatusBadge(tun.status)
                }
                Spacer(Modifier.height(8.dp))
                DetailRow("Endpunkt", tun.endpoint)
                DetailRow("Verschlüsselung", tun.cipher)
                DetailRow("Key-Fingerprint", tun.fingerprint)
                DetailRow(
                    "Latenz / Keepalive",
                    "${tun.latencyMs} ms · ${tun.keepaliveSec}s",
                )
                DetailRow(
                    "Traffic RX / TX",
                    String.format(Locale.GERMANY, "%.1f GB / %.1f GB", tun.rxGb, tun.txGb),
                )
                DetailRow("Letzter Handshake", formatRelativeDe(tun.lastHandshakeAt))

                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = { onTunnelAction(tun.id, "ping") },
                        modifier = Modifier.weight(1f).height(44.dp),
                    ) {
                        Icon(Icons.Rounded.NetworkCheck, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Verbindung prüfen", fontSize = 12.sp)
                    }
                    FilledTonalButton(
                        onClick = { onTunnelAction(tun.id, "rotate_keys") },
                        modifier = Modifier.weight(1f).height(44.dp),
                    ) {
                        Icon(Icons.Rounded.Key, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Key rotieren", fontSize = 12.sp)
                    }
                }
            }
        }
    }
}
