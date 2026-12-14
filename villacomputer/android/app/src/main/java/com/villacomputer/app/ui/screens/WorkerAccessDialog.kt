package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

internal data class AccessRequest(val worker: String = "", val revoke: Boolean = false)

@Composable
internal fun WorkerAccessDialog(
    request: AccessRequest,
    onAccess: suspend (String, Boolean) -> String?,
    onDismiss: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var worker by remember { mutableStateOf(request.worker) }
    var busy by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    // Never use rememberSaveable or a clipboard for credentials.
    var code by remember { mutableStateOf<String?>(null) }
    val close = {
        code = null
        onDismiss()
    }
    val invitation = code
    if (invitation != null) {
        LaunchedEffect(Unit) {
            delay(600_000L)
            close()
        }
    }

    AlertDialog(
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
        onDismissRequest = { if (!busy) close() },
        title = {
            Text(when {
                invitation != null -> "Einmalcode für $worker"
                request.revoke -> "Zugang widerrufen?"
                else -> "Rechner einladen"
            })
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                when {
                    invitation != null -> {
                        Text("Gib den Code innerhalb von zehn Minuten am Rechner ein. Er gilt einmal und wird nach dem Schließen nicht mehr angezeigt.")
                        Text(invitation, fontFamily = FontFamily.Monospace)
                    }
                    request.revoke -> Text("Für $worker werden der bisherige Zugang und offene Einladungen sofort ungültig.")
                    else -> {
                        OutlinedTextField(
                            value = worker,
                            onValueChange = { worker = it.take(64) },
                            label = { Text("Rechner-ID") },
                            enabled = request.worker.isEmpty() && !busy && !failed,
                            singleLine = true,
                        )
                        Text("Für diese ID werden bisherige Zugangsdaten und offene Einladungen sofort ungültig. Der neue Code gilt zehn Minuten.")
                    }
                }
                if (failed) Text("Änderung nicht bestätigt. Bitte vor einem neuen Versuch den Zugang prüfen.")
            }
        },
        confirmButton = {
            if (invitation != null || failed) {
                TextButton(onClick = close) { Text("Schließen") }
            } else {
                Button(
                    enabled = !busy && worker.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")),
                    onClick = {
                        if (!busy) {
                            busy = true
                            scope.launch {
                                try {
                                    val result = onAccess(worker, request.revoke)
                                    if (request.revoke) close() else code = checkNotNull(result)
                                } catch (cancelled: CancellationException) {
                                    throw cancelled
                                } catch (_: Exception) {
                                    failed = true
                                } finally {
                                    busy = false
                                }
                            }
                        }
                    },
                ) {
                    Text(if (busy) "Bitte warten …" else if (request.revoke) "Widerrufen" else "Code erstellen")
                }
            }
        },
        dismissButton = {
            if (invitation == null && !failed) {
                TextButton(onClick = close, enabled = !busy) { Text("Abbrechen") }
            }
        },
    )
}
