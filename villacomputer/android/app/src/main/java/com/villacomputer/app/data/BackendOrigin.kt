package com.villacomputer.app.data

import java.net.URI
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

internal const val INVALID_BACKEND_ADDRESS =
    "Gib eine vollständige HTTPS-Adresse ohne Pfad, Zusätze oder Zugangsdaten ein."

internal const val BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT =
    "Melde dich vor dem Serverwechsel ab. Deine eingegebene Adresse bleibt erhalten."

internal fun parseBackendOrigin(input: String): HttpUrl? {
    val candidate = input.trim()
    val uri = runCatching { URI(candidate) }.getOrNull() ?: return null
    if (!uri.scheme.equals("https", ignoreCase = true) || uri.rawAuthority.isNullOrEmpty() ||
        uri.rawAuthority.endsWith(":") || '%' in uri.rawAuthority ||
        '@' in candidate || uri.rawPath !in setOf("", "/") ||
        uri.rawQuery != null || uri.rawFragment != null
    ) return null
    return candidate.toHttpUrlOrNull()?.takeIf {
        it.isHttps && it.username.isEmpty() && it.password.isEmpty() && it.encodedPath == "/"
    }
}

internal fun commitBackendAddress(
    draft: String,
    saved: String,
    save: (String) -> Boolean,
    next: (String) -> Unit,
): String? {
    val address = draft.trim().ifBlank { saved }
    if (parseBackendOrigin(address) == null) return INVALID_BACKEND_ADDRESS
    if (!save(address)) return BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT
    next(address)
    return null
}
