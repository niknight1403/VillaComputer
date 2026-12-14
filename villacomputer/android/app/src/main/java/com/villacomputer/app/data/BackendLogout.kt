package com.villacomputer.app.data

import kotlinx.coroutines.CancellationException

internal enum class BackendLogoutResult {
    NO_LOCAL_SESSION,
    SERVER_CONFIRMED,
    SERVER_UNCONFIRMED,
}

internal suspend fun completeBackendLogout(
    token: String?,
    revoke: suspend (String) -> Boolean,
    clear: () -> Unit,
): BackendLogoutResult {
    try {
        if (token.isNullOrBlank()) return BackendLogoutResult.NO_LOCAL_SESSION
        return try {
            if (revoke(token)) BackendLogoutResult.SERVER_CONFIRMED
            else BackendLogoutResult.SERVER_UNCONFIRMED
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            BackendLogoutResult.SERVER_UNCONFIRMED
        }
    } finally {
        clear()
    }
}

internal fun backendLogoutMessage(result: BackendLogoutResult): String = when (result) {
    BackendLogoutResult.NO_LOCAL_SESSION -> "Auf diesem Gerät ist keine Anmeldung mehr gespeichert."
    BackendLogoutResult.SERVER_CONFIRMED -> "Abgemeldet. Der Server hat den Sitzungswiderruf bestätigt."
    BackendLogoutResult.SERVER_UNCONFIRMED ->
        "Auf diesem Gerät abgemeldet. Der bisherige Server hat den Sitzungswiderruf nicht bestätigt."
}
