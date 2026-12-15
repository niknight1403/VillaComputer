package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
internal fun ConnectionActions(
    checking: Boolean,
    message: String?,
    onCheck: () -> Unit,
    onSync: () -> Unit,
    syncing: Boolean = false,
) {
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(
            onClick = onCheck,
            enabled = !checking,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("connection-check"),
        ) {
            Text("Speichern und Verbindung prüfen")
        }
        Text(
            text = if (checking) "Server wird geprüft …" else message.orEmpty(),
            modifier = Modifier.fillMaxWidth().testTag("connection-status").semantics {
                liveRegion = LiveRegionMode.Polite
            },
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodyMedium,
        )
        Button(
            onClick = onSync,
            enabled = !checking && !syncing,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("connection-sync"),
        ) {
            Text(if (syncing) "Synchronisierung läuft …" else "Jetzt synchronisieren")
        }
    }
}
