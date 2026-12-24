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
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import okhttp3.Call
import okhttp3.Callback
import okhttp3.Response
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/**
 * Sicherer HTTPS-JSON-Client für das VillaComputer-Backend (https://villacomputer-api-production.up.railway.app).
 * Sendet Sitzungstoken ausschließlich im Authorization-Header.
 */
object ApiClient {
    val http: OkHttpClient = OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

    fun buildRouteUrl(baseUrl: String, route: String): String {
        val cleanBase = requireNotNull(parseBackendOrigin(baseUrl.ifBlank { BuildConfig.API_BASE_URL })) {
            INVALID_BACKEND_ADDRESS
        }.toString().removeSuffix("/")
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

    suspend fun get(baseUrl: String, route: String, token: String? = null): String =
        getJsonWithClient(baseUrl, route, token, http)

    internal suspend fun getJsonWithClient(
        baseUrl: String,
        route: String,
        token: String?,
        client: OkHttpClient,
    ): String {
        val request = Request.Builder()
            .url(buildRouteUrl(baseUrl, route))
            .applyAuth(token)
            .get()
            .build()
        return executeCancellable(client.newCall(request), ::readJson)
    }

    suspend fun postJson(
        baseUrl: String,
        route: String,
        jsonBody: String,
        token: String? = null,
    ): String = postJsonWithClient(baseUrl, route, jsonBody, token, http)

    internal suspend fun postJsonWithClient(
        baseUrl: String,
        route: String,
        jsonBody: String,
        token: String?,
        client: OkHttpClient,
    ): String {
        val request = Request.Builder()
            .url(buildRouteUrl(baseUrl, route))
            .applyAuth(token)
            .post(jsonBody.toRequestBody(JSON_MEDIA))
            .build()
        return executeCancellable(client.newCall(request), ::readJson)
    }

    // Bounded, read-only audit transport. Do not retain arbitrary remote error
    // strings or an oversized response body in the client or UI.
    internal suspend fun getBounded(baseUrl: String, route: String, token: String, maxBytes: Int): String {
        require(maxBytes in 1..262144)
        val request = Request.Builder().url(buildRouteUrl(baseUrl, route))
            .applyAuth(token).get().build()
        return executeCancellable(http.newCall(request)) { readBoundedJson(it, maxBytes) }
    }

    internal suspend fun postBounded(baseUrl: String, route: String, token: String, payload: String, maxBytes: Int): String {
        require(maxBytes in 1..262144)
        val request = Request.Builder().url(buildRouteUrl(baseUrl, route))
            .applyAuth(token).post(payload.toRequestBody(JSON_MEDIA)).build()
        // Do not automatically replay a mutation after a lost connection.
        val client = http.newBuilder().retryOnConnectionFailure(false).build()
        return executeCancellable(client.newCall(request)) { readBoundedJson(it, maxBytes) }
    }

    private fun readJson(response: Response): String {
        val body = response.body?.string().orEmpty()
        if (!response.isSuccessful) throw IOException(extractErrorMessage(response.code, body))
        return body
    }

    // Stops the local transport while waiting for headers or body. A server may
    // already have acted on an accepted request; cancellation is not a rollback.
    private suspend fun <T> executeCancellable(call: Call, decode: (Response) -> T): T =
        suspendCancellableCoroutine { continuation ->
            continuation.invokeOnCancellation { call.cancel() }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    continuation.resumeWithException(e)
                }

                override fun onResponse(call: Call, response: Response) {
                    val result = try {
                        response.use(decode)
                    } catch (e: Exception) {
                        continuation.resumeWithException(e)
                        return
                    }
                    continuation.resume(result)
                }
            })
        }

    private fun extractErrorMessage(code: Int, body: String): String {
        val parsed = runCatching { json.decodeFromString<MutationResponse>(body) }.getOrNull()
        val msg = parsed?.error ?: parsed?.message
        val safeMessage = msg?.replace(Regex("(?i)(bearer\\s+|vc_run_)[A-Za-z0-9._-]+"), "[redacted]")?.take(160)
        return "HTTP $code: ${safeMessage ?: "Anfrage abgelehnt."}"
    }

    internal fun healthRequest(baseUrl: String): Request {
        return Request.Builder().url(buildRouteUrl(baseUrl, "/api/v1/health"))
            .header("Accept", "application/json").get().build()
    }

    internal suspend fun checkHealth(baseUrl: String, client: OkHttpClient): HealthResponse =
        executeCancellable(client.newCall(healthRequest(baseUrl)), ::readBackendHealth)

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

    suspend fun queueDiagnostics(baseUrl: String, token: String): Long =
        diagnosticQueueId(postJson(baseUrl, "/api/v1/compute/jobs", """{"kind":"diagnostics"}""", token))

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
