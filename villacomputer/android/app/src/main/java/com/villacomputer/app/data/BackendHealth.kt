package com.villacomputer.app.data

import com.villacomputer.app.model.HealthResponse
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Response

private val schemaPattern = Regex("([0-9]{1,6})[.]([0-9]{1,6})")

internal fun backendHealthSummary(health: HealthResponse): String {
    if (!health.ok || health.service != "VillaComputer Backend") {
        return "Antwort erhalten, aber kein funktionsfähiges VillaComputer-Backend bestätigt."
    }
    val version = schemaPattern.matchEntire(health.schemaVersion)
        ?: return "Backend erreichbar. Die Schnittstellenversion konnte nicht bestätigt werden."
    val major = version.groupValues[1].toInt()
    val minor = version.groupValues[2].toInt()
    if (major < 1 || major == 1 && minor < 3) {
        return "Backend erreichbar, aber Schema $major.$minor ist zu alt. Für den Autopilot ist mindestens 1.3 nötig."
    }
    if (health.sqliteDriver != "pdo_sqlite" || health.capabilities == null) {
        return "Backend erreichbar. Datenbanktreiber oder Laufzeitangaben fehlen; Kompatibilität nicht bestätigt."
    }
    return "Backend erreichbar. Schema $major.$minor erkannt. Anmeldung und Worker wurden nicht geprüft."
}


internal class HealthReplyFailure(message: String) : IOException(message)

internal fun connectionFailureMessage(error: Exception): String = when (error) {
    is java.net.UnknownHostException -> "Servername nicht gefunden. Prüfe Adresse und Internetverbindung."
    is java.net.SocketTimeoutException -> "Zeitüberschreitung. Prüfe das Netzwerk und versuche es erneut."
    is java.net.ConnectException -> "Verbindung fehlgeschlagen. Prüfe Server und Port."
    is javax.net.ssl.SSLException -> "TLS-Verbindung fehlgeschlagen. Prüfe Serveradresse, Zertifikat und Gerätezeit."
    else -> "Verbindungstest fehlgeschlagen. Prüfe Erreichbarkeit, TLS und Serveradresse."
}

private fun httpFailureMessage(response: Response): String {
    val code = response.code
    val retrySeconds = response.header("Retry-After")?.toIntOrNull()?.takeIf { it in 1..86400 }
    val retry = if (retrySeconds != null) "In $retrySeconds Sekunden erneut prüfen." else "Später erneut prüfen."
    val hint = when (code) {
        401, 403 -> "Zugriff verweigert. Prüfe die Freigabe der Statusroute."
        404 -> "Statusroute fehlt. Prüfe Serveradresse und Backend-Installation."
        429 -> "Zu viele Anfragen. $retry"
        502, 504 -> "Gateway erreicht das Backend nicht rechtzeitig. $retry"
        503 -> "Dienst vorübergehend nicht verfügbar. $retry"
        in 500..599 -> "Serverfehler. $retry"
        else -> "Unerwartete Antwort. Prüfe die Serveradresse."
    }
    return "HTTP $code · $hint"
}

private val healthJson = Json { ignoreUnknownKeys = true }

internal fun readBackendHealth(response: Response): HealthResponse {
    if (response.code in 300..399) {
        throw HealthReplyFailure("Der Backend-Server leitet weiter. Trage die endgültige HTTPS-Adresse ein.")
    }
    if (response.code != 200) throw HealthReplyFailure(httpFailureMessage(response))
    val body = response.body ?: throw HealthReplyFailure("Der Server hat keine Daten geliefert.")
    val type = body.contentType()
    if (type == null || type.type != "application" || type.subtype != "json") {
        throw HealthReplyFailure("Der Server hat keine JSON-Antwort geliefert.")
    }
    val raw = try {
        val source = body.source()
        if (source.request(65537L)) throw HealthReplyFailure("Die Serverantwort ist größer als 64 KiB.")
        source.readUtf8()
    } catch (e: HealthReplyFailure) {
        throw e
    } catch (e: IOException) {
        throw HealthReplyFailure("Die Serverantwort wurde unterbrochen oder konnte nicht gelesen werden.")
    }
    return try {
        healthJson.decodeFromString<HealthResponse>(raw)
    } catch (e: SerializationException) {
        throw HealthReplyFailure("Die JSON-Antwort des Backends ist unvollständig oder ungültig.")
    }
}

internal suspend fun probeBackendHealth(
    baseUrl: String,
    client: OkHttpClient = ApiClient.http,
): RepoResult<HealthResponse> =
    try {
        val h = ApiClient.checkHealth(baseUrl, client)
        RepoResult.Live(h, message = backendHealthSummary(h))
    } catch (e: CancellationException) {
        throw e
    } catch (e: HealthReplyFailure) {
        RepoResult.Error(e.message ?: "Serverantwort konnte nicht geprüft werden.")
    } catch (e: IllegalArgumentException) {
        RepoResult.Error("Verbindungstest fehlgeschlagen. Prüfe die HTTPS-Adresse und die Serverantwort.")
    } catch (e: Exception) {
        RepoResult.Error(connectionFailureMessage(e))
    }
