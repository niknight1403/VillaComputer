package com.villacomputer.app.data

import okhttp3.Response
import java.io.IOException

/** Peek only the admitted bytes. Do not retain raw bodies from failed requests. */
internal fun readBoundedJson(response: Response, maxBytes: Int): String {
    require(maxBytes in 1..262144)
    if (!response.isSuccessful) throw IOException("HTTP ${response.code}: Anfrage nicht bestätigt.")
    val raw = response.peekBody(maxBytes.toLong() + 1).bytes()
    if (raw.size > maxBytes) throw IOException("Antwort überschreitet das Größenlimit.")
    return raw.toString(Charsets.UTF_8)
}
