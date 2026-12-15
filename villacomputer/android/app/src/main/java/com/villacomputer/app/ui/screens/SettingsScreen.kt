package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Logout
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.data.commitBackendAddress
import com.villacomputer.app.model.AppSettings
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.components.SectionHeader
import com.villacomputer.app.ui.components.StatusBadge
import com.villacomputer.app.ui.components.formatRelativeDe
import com.villacomputer.app.ui.theme.LocalVillaColors

@Composable
@OptIn(ExperimentalComposeUiApi::class)
fun SettingsScreen(
    ui: VillaUiState,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Boolean,
    onTestHealth: (String) -> Unit,
    onFlushSync: () -> Unit,
    onLogin: (String, String, String?) -> Unit,
    onLogout: () -> Unit,
) {
    val vc = LocalVillaColors.current
    val settings = ui.settings
    var apiUrlInput by remember(settings.baseUrl) { mutableStateOf(settings.baseUrl) }
    var deviceNameInput by remember(settings.deviceName) { mutableStateOf(settings.deviceName) }
    var showAuthDialog by remember { mutableStateOf(false) }
    // A session change can dismiss the old error but must not overwrite the address draft.
    var addressError by remember(settings.baseUrl, ui.user != null) { mutableStateOf<String?>(null) }

    fun submitConnection(action: (String) -> Unit) {
        addressError = commitBackendAddress(
            draft = apiUrlInput,
            saved = settings.baseUrl,
            save = { address ->
                onUpdateSettings {
                    it.copy(
                        baseUrl = address,
                        deviceName = deviceNameInput.trim().ifBlank { it.deviceName },
                    )
                }
            },
            next = { address ->
                apiUrlInput = address
                action(address)
            },
        )
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize().testTag("villa-settings").semantics { testTagsAsResourceId = true },
        contentPadding = PaddingValues(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. Account & Auth
        item { SectionHeader(title = "KONTO & AUTHENTIFIZIERUNG") }
        item {
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ui.user?.displayName ?: "Nicht angemeldet", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text(
                            "@${ui.user?.username ?: "gast"} · Rolle: ${ui.user?.role ?: "—"}",
                            fontSize = 12.sp,
                            color = vc.mutedText,
                        )
                        Text(
                            "Gerät: ${settings.deviceName} (${settings.deviceId})",
                            fontSize = 11.sp,
                            fontFamily = FontFamily.Monospace,
                            color = vc.mutedText,
                        )
                    }
                    StatusBadge(if (ui.isOnline) "VERBUNDEN" else "OFFLINE", if (ui.isOnline) vc.green else vc.amber)
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    Button(
                        onClick = { showAuthDialog = true },
                        modifier = Modifier.weight(1f).height(44.dp),
                    ) {
                        Icon(Icons.Rounded.Person, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Anmelden", fontSize = 12.sp)
                    }
                    if (ui.user != null) {
                        OutlinedButton(
                            onClick = onLogout,
                            enabled = !ui.isSigningOut,
                            modifier = Modifier.height(44.dp),
                        ) {
                            Icon(Icons.AutoMirrored.Rounded.Logout, contentDescription = "Abmelden", modifier = Modifier.size(16.dp))
                        }
                    }
                }
                if (ui.user == null) {
                    Text(
                        "Neuanmeldung ist bis zur sicheren Admin-Ersteinrichtung gesperrt.",
                        fontSize = 11.sp,
                        color = vc.mutedText,
                    )
                }
            }
        }

        // 2. Theme
        item { SectionHeader(title = "DESIGN & DARSTELLUNG") }
        item {
            CompactCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Dark-OLED-Modus (Standard)", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                        Text(
                            if (settings.darkTheme) "Near-Black OLED mit Grafit-Karten & Cyan-Akzenten" else "Optionaler heller Kontrastmodus aktiv",
                            fontSize = 12.sp,
                            color = vc.mutedText,
                        )
                    }
                    Switch(
                        checked = settings.darkTheme,
                        onCheckedChange = { dark -> onUpdateSettings { it.copy(darkTheme = dark) } },
                    )
                }
            }
        }

        // 3. Refresh intervals
        item { SectionHeader(title = "AKTUALISIERUNGSINTERVALL") }
        item {
            val intervals = listOf(
                0 to "Manuell",
                5 to "5 Sek.",
                10 to "10 Sek.",
                30 to "30 Sek.",
                60 to "60 Sek.",
            )
            CompactCard {
                Text("Automatisches Live-Polling", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                Spacer(Modifier.height(8.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(intervals) { (sec, lbl) ->
                        FilterChip(
                            selected = settings.refreshIntervalSeconds == sec,
                            onClick = { onUpdateSettings { it.copy(refreshIntervalSeconds = sec) } },
                            label = { Text(lbl, fontSize = 12.sp) },
                        )
                    }
                }
            }
        }

        // 4. Benachrichtigungen
        item { SectionHeader(title = "BENACHRICHTIGUNGEN & ALARMIERUNGEN") }
        item {
            CompactCard {
                AlertToggleRow(
                    title = "Node-Ausfall & Tunnel-Abbruch",
                    subtitle = "Sofort warnen, wenn Hetzner/Oracle/Ollama nicht antwortet",
                    checked = settings.alertNodeOffline,
                    onCheckedChange = { v -> onUpdateSettings { it.copy(alertNodeOffline = v) } },
                )
                HorizontalDivider(color = vc.border, thickness = 0.5.dp, modifier = Modifier.padding(vertical = 6.dp))
                AlertToggleRow(
                    title = "API-Cascade Quota-Fallback",
                    subtitle = "Hinweis bei HTTP 429 / Wechsel zwischen OpenRouter, Groq & Gemini",
                    checked = settings.alertQuotaFallback,
                    onCheckedChange = { v -> onUpdateSettings { it.copy(alertQuotaFallback = v) } },
                )
                HorizontalDivider(color = vc.border, thickness = 0.5.dp, modifier = Modifier.padding(vertical = 6.dp))
                AlertToggleRow(
                    title = "Job-Fehler & Abbrüche",
                    subtitle = "Alarmierung bei fehlgeschlagenen GPU-/CPU-Jobs",
                    checked = settings.alertJobError,
                    onCheckedChange = { v -> onUpdateSettings { it.copy(alertJobError = v) } },
                )
                HorizontalDivider(color = vc.border, thickness = 0.5.dp, modifier = Modifier.padding(vertical = 6.dp))
                AlertToggleRow(
                    title = "Ephemeral-Runner Ablaufwarnung",
                    subtitle = "Rechtzeitig vor Colab-/Kaggle-Timeout zur Checkpoint-Übergabe warnen",
                    checked = settings.alertRunnerExpiry,
                    onCheckedChange = { v -> onUpdateSettings { it.copy(alertRunnerExpiry = v) } },
                )
            }
        }

        // 5. Backend API & SQLite Offline Sync
        item { SectionHeader(title = "API-VERBINDUNG & LOKALER SQLITE-CACHE") }
        item {
            CompactCard {
                BackendAddressField(apiUrlInput, addressError) {
                    apiUrlInput = it
                    addressError = null
                }
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = deviceNameInput,
                    onValueChange = { deviceNameInput = it },
                    label = { Text("Gerätename für Backend-Registrierung") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                ConnectionActions(
                    checking = ui.isCheckingBackend,
                    syncing = ui.isSyncingQueue,
                    message = ui.backendCheckMessage.takeIf { apiUrlInput.trim() == settings.baseUrl },
                    onCheck = { submitConnection(onTestHealth) },
                    onSync = { submitConnection { onFlushSync() } },
                )
                Spacer(Modifier.height(10.dp))
                DetailRow("Letzter SQLite-Snapshot", formatRelativeDe(ui.dbStats.lastSyncEpochSec))
                DetailRow("Gecachte Nodes / Jobs", "${ui.dbStats.cachedNodeCount} / ${ui.dbStats.cachedJobCount}")
                DetailRow("Offene Sync-Warteschlange", "${ui.pendingSyncItems.size} Aktion(en)")

                if (ui.pendingSyncItems.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    Text("Ausstehende Offline-Aktionen:", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = vc.amber)
                    ui.pendingSyncItems.forEach { item ->
                        val errSuffix = if (item.lastError.isNotBlank()) " · Fehler: ${item.lastError}" else ""
                        Text(
                            "• ${item.descriptionDe} (${item.status}$errSuffix)",
                            fontSize = 11.sp,
                            color = vc.mutedText,
                            modifier = Modifier.padding(top = 2.dp),
                        )
                    }
                }
            }
        }
    }

    if (showAuthDialog) {
        AuthAccountDialog(
            onDismiss = { showAuthDialog = false },
            onLogin = { u, p, code ->
                onLogin(u, p, code)
                showAuthDialog = false
            },
        )
    }
}

@Composable
private fun AlertToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    val vc = LocalVillaColors.current
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            Text(subtitle, fontSize = 11.sp, color = vc.mutedText)
        }
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

@Composable
private fun AuthAccountDialog(
    onDismiss: () -> Unit,
    onLogin: (String, String, String?) -> Unit,
) {
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var setupMode by remember { mutableStateOf(false) }
    var setupCode by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Anmelden", fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = username,
                    onValueChange = { username = it },
                    label = { Text("Benutzername") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = password,
                    onValueChange = { password = it },
                    label = { Text("Passwort") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                TextButton(onClick = {
                    setupMode = !setupMode
                    setupCode = ""
                    if (setupMode && username.isBlank()) username = "niknight1403"
                }) { Text(if (setupMode) "Normale Anmeldung" else "Administrator erstmals einrichten") }
                if (setupMode) {
                    Text("Das gewählte Passwort gilt auch für spätere Anmeldungen.")
                    OutlinedTextField(
                        value = setupCode,
                        onValueChange = { setupCode = it },
                        label = { Text("Einmaliger Einrichtungscode") },
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        },
        confirmButton = {
            Button(
                enabled = username.isNotBlank() && password.isNotEmpty() &&
                    (!setupMode || setupCode.trim().matches(Regex("[0-9a-fA-F]{64}"))),
                onClick = {
                    val chosen = password
                    val code = if (setupMode) setupCode.trim() else null
                    password = ""
                    setupCode = ""
                    onLogin(username.trim(), chosen, code)
                },
            ) {
                Text(if (setupMode) "Einrichten und anmelden" else "Anmelden")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Abbrechen") }
        },
    )
}
