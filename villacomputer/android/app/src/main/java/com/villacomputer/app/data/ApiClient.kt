package com.villacomputer.app.data

import com.villacomputer.app.BuildConfig
import com.villacomputer.app.model.WorkerStatus
import com.villacomputer.app.model.AuthResponse
import com.villacomputer.app.model.HealthResponse
import com.villacomputer.app.model.MutationResponse
import com.villacomputer.app.model.SyncQueueItem
import com.villacomputer.app.model.SyncResponse
import com.villacomputer.app.model.VillaStateResponse
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/**
 * Sicherer HTTPS-JSON-Client für das VillaComputer-Backend (https://villacomputer-api.tooyn.io).
 * Sendet Sitzungstoken ausschließlich im Authorization-Header.
 */
object ApiClient {
    val http: OkHttpClient = OkHttpClient.Builder()
        .followRedirects(false)
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

    fun buildRouteUrl(baseUrl: String, route: String): String {
        val cleanBase = (baseUrl.ifBlank { BuildConfig.API_BASE_URL }).trimEnd('/')
        val normalizedRoute = if (route.startsWith("/")) route else "/$route"
        val encoded = URLEncoder.encode(normalizedRoute, "UTF-8")
        return "$cleanBase/api.php?route=$encoded"
    }

    private fun Request.Builder.applyAuth(token: String?): Request.Builder {
        if (!token.isNullOrBlank()) {
            header("Authorization", "Bearer $token")
        }
        header("Accept", "application/json")
        return this
    }

    suspend fun get(baseUrl: String, route: String, token: String? = null): String = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(buildRouteUrl(baseUrl, route))
            .applyAuth(token)
            .get()
            .build()
        http.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException(extractErrorMessage(resp.code, body))
            }
            body
        }
    }

    suspend fun postJson(
        baseUrl: String,
        route: String,
        jsonBody: String,
        token: String? = null,
    ): String = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(buildRouteUrl(baseUrl, route))
            .applyAuth(token)
            .post(jsonBody.toRequestBody(JSON_MEDIA))
            .build()
        http.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException(extractErrorMessage(resp.code, body))
            }
            body
        }
    }

    private fun extractErrorMessage(code: Int, body: String): String {
        val parsed = runCatching { json.decodeFromString<MutationResponse>(body) }.getOrNull()
        val msg = parsed?.error ?: parsed?.message
        val safeMessage = msg?.replace(Regex("(?i)(bearer\\s+|vc_run_)[A-Za-z0-9._-]+"), "[redacted]")?.take(160)
        return "HTTP $code: ${safeMessage ?: "Anfrage abgelehnt."}"
    }

    internal fun healthRequest(baseUrl: String): Request {
        val candidate = baseUrl.ifBlank { BuildConfig.API_BASE_URL }.trim()
        val origin = candidate.toHttpUrlOrNull()
        require(origin != null && origin.isHttps && origin.username.isEmpty() &&
            origin.password.isEmpty() && '@' !in candidate && origin.encodedPath == "/" &&
            origin.query == null && origin.fragment == null) {
            "Für den Verbindungstest ist eine HTTPS-Serveradresse ohne Pfad oder Zugangsdaten nötig."
        }
        return Request.Builder().url(buildRouteUrl(origin.toString(), "/api/v1/health"))
            .header("Accept", "application/json").get().build()
    }

    suspend fun checkHealth(baseUrl: String): HealthResponse = withContext(Dispatchers.IO) {
        http.newCall(healthRequest(baseUrl)).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Verbindungstest: HTTP ${response.code}.")
            val body = response.body ?: throw IOException("Der Server hat keine Daten geliefert.")
            val type = body.contentType()
            if (type == null || type.type != "application" || type.subtype != "json") {
                throw IOException("Der Server hat keine JSON-Antwort geliefert.")
            }
            val source = body.source()
            if (source.request(65537L)) throw IOException("Die Serverantwort ist größer als 64 KiB.")
            json.decodeFromString<HealthResponse>(source.readUtf8())
        }
    }

    suspend fun authLogin(
        baseUrl: String,
        username: String,
        password: String,
        deviceId: String,
        deviceName: String,
    ): AuthResponse {
        val body = buildJsonObject {
            put("username", username)
            put("password", password)
            put("device_id", deviceId)
            put("device_name", deviceName)
        }.toString()
        val raw = postJson(baseUrl, "/api/v1/auth/login", body)
        return json.decodeFromString(raw)
    }

    suspend fun authFirstAdmin(
        baseUrl: String,
        username: String,
        password: String,
        setupCode: String,
    ): AuthResponse = withContext(Dispatchers.IO) {
        val url = buildRouteUrl(baseUrl, "/api/v1/auth/bootstrap")
        require(url.startsWith("https://", ignoreCase = true)) { "Die Ersteinrichtung benötigt HTTPS." }
        require(setupCode.matches(Regex("[0-9a-fA-F]{64}"))) { "Ungültiger Einrichtungscode." }
        val secretBytes = password.toByteArray(Charsets.UTF_8)
        val validPassword = secretBytes.size in 12..72 && password.indexOf(0.toChar()) < 0
        secretBytes.fill(0)
        require(validPassword) { "Das Passwort muss 12–72 UTF-8-Bytes lang sein." }
        val payload = buildJsonObject {
            put("username", username)
            put("password", password)
        }.toString()
        val request = Request.Builder().url(url)
            .header("X-VC-Bootstrap-Token", setupCode)
            .post(payload.toRequestBody(JSON_MEDIA)).build()
        http.newBuilder().retryOnConnectionFailure(false).build().newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                val message = when (response.code) {
                    409 -> "Ersteinrichtung abgeschlossen. Melde dich ohne Einrichtungscode an."
                    401 -> "Benutzername oder Einrichtungscode ist nicht autorisiert."
                    422 -> "Die Eingaben für die Ersteinrichtung sind ungültig."
                    else -> "Ersteinrichtung nicht bestätigt (HTTP ${response.code})."
                }
                throw IOException(message)
            }
            val auth = json.decodeFromString<AuthResponse>(response.body?.string().orEmpty())
            val user = auth.user
            check(auth.ok && user != null && user.role == "admin" && user.username == username) {
                "Die Administratoranmeldung wurde nicht bestätigt."
            }
            auth
        }
    }

    suspend fun authLogout(baseUrl: String, token: String): MutationResponse {
        val raw = postJson(baseUrl, "/api/v1/auth/logout", "{}", token)
        return json.decodeFromString(raw)
    }

    suspend fun fetchState(baseUrl: String, token: String): VillaStateResponse {
        val raw = get(baseUrl, "/api/v1/state", token)
        return json.decodeFromString(raw)
    }

    private val workerJson = Json(json) { coerceInputValues = true }

    internal fun accessBody(worker: String): String {
        require(worker.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")))
        return buildJsonObject { put("worker", worker) }.toString()
    }

    @kotlinx.serialization.Serializable
    private class Invitation(val ok: Boolean, val code: String)

    internal fun invitationCode(body: String): String {
        val invite = json.decodeFromString<Invitation>(body)
        check(invite.ok && invite.code.matches(Regex("[a-f0-9]{64}")))
        return invite.code
    }

    suspend fun inviteWorker(base: String, token: String, worker: String): String =
        invitationCode(postJson(base, "/api/v1/compute/invite", accessBody(worker), token))

    suspend fun revokeWorker(base: String, token: String, worker: String) {
        check(postMutation(base, token, "/api/v1/compute/revoke", accessBody(worker)).ok)
    }

    suspend fun workerStatus(baseUrl: String, token: String): WorkerStatus {
        val raw = get(baseUrl, "/api/v1/compute/status", token)
        return workerJson.decodeFromString<WorkerStatus>(raw).also {
            check(it.ok) { "Worker-Status nicht verfügbar." }
        }
    }

    internal fun intakeBody(worker: String, paused: Boolean): String = buildJsonObject {
        put("worker", worker)
        put("paused", paused)
    }.toString()

    suspend fun setIntake(baseUrl: String, token: String, worker: String, paused: Boolean) {
        val response = postMutation(baseUrl, token, "/api/v1/compute/intake", intakeBody(worker, paused))
        check(response.ok) { "Änderung der Auftragsannahme wurde nicht bestätigt." }
    }

    suspend fun queueDiagnostics(baseUrl: String, token: String) {
        val response = postMutation(baseUrl, token, "/api/v1/compute/jobs", """{"kind":"diagnostics"}""")
        check(response.ok) { "Diagnose wurde nicht bestätigt." }
    }

    suspend fun postMutation(
        baseUrl: String,
        token: String,
        route: String,
        payloadJson: String,
    ): MutationResponse {
        val raw = postJson(baseUrl, route, payloadJson, token)
        return json.decodeFromString(raw)
    }

    suspend fun syncBatch(
        baseUrl: String,
        token: String,
        items: List<SyncQueueItem>,
    ): SyncResponse {
        val arr = JsonArray(
            items.map { item ->
                val payloadElement = runCatching {
                    json.parseToJsonElement(item.payloadJson)
                }.getOrElse { JsonObject(emptyMap()) }
                buildJsonObject {
                    put("client_mutation_id", JsonPrimitive(item.clientMutationId))
                    put("endpoint", JsonPrimitive(item.endpoint))
                    put("payload", payloadElement)
                }
            }
        )
        val body = buildJsonObject { put("mutations", arr) }.toString()
        val raw = postJson(baseUrl, "/api/v1/sync", body, token)
        return json.decodeFromString(raw)
    }
}
