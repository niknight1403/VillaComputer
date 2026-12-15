package com.villacomputer.app.data

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive

/** Apply an arriving response only to the same authenticated session. */
internal suspend fun <Reply, Result> syncInCurrentSession(
    token: String,
    currentToken: () -> String?,
    send: suspend () -> Reply,
    applyReply: (Reply) -> RepoResult<Result>,
    clearSession: () -> Unit,
    recordFailure: () -> Unit,
): RepoResult<Result> {
    val reply = try {
        send()
    } catch (cancelled: CancellationException) {
        throw cancelled
    } catch (error: Exception) {
        currentCoroutineContext().ensureActive()
        if (token != currentToken()) return staleSyncSession()
        if (error is java.io.IOException && error.message?.startsWith("HTTP 401:") == true) {
            clearSession()
            return RepoResult.Error("Sitzung abgelaufen. Bitte erneut anmelden.")
        }
        recordFailure()
        return RepoResult.Error("Synchronisierung fehlgeschlagen. Lokale Aufträge bleiben gespeichert.")
    }
    currentCoroutineContext().ensureActive()
    if (token != currentToken()) return staleSyncSession()
    return applyReply(reply)
}

private fun staleSyncSession() =
    RepoResult.Error("Sitzung hat sich geändert. Lokale Aufträge wurden nicht als erledigt markiert.")
