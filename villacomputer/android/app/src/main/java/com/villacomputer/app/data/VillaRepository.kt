package com.villacomputer.app.data

import kotlinx.coroutines.CancellationException
import com.villacomputer.app.model.*
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.UUID

sealed class RepoResult<out T> {
    data class Live<T>(val data: T, val message: String? = null, val trace: List<String> = emptyList()) : RepoResult<T>()
    data class OfflineQueued<T>(val data: T, val message: String) : RepoResult<T>()
    data class Error(val message: String) : RepoResult<Nothing>()
}

class VillaRepository(private val db: VillaLocalDatabase) {

    fun loadCachedState(): VillaStateResponse =
        db.loadSnapshot()?.takeIf { it.backend.clusterId != "vc-prod-eu-central" } ?: SeedData.initialSnapshot()

    fun loadSettings(): AppSettings = db.loadSettings()

    fun saveSettings(settings: AppSettings) = db.saveSettings(settings)

    fun loadToken(): String? = db.loadToken()

    fun loadUser(): UserInfo? = db.loadUser()

    fun loadPendingSync(): List<SyncQueueItem> = db.getPendingMutations()

    fun getDbStats(): LocalDbStats = db.getDbStats()

    suspend fun ensureSessionAndRefresh(settings: AppSettings): RepoResult<VillaStateResponse> {
        return try {
            val token = db.loadToken() ?: return RepoResult.Error("Anmeldung erforderlich.")

            val state = try {
                ApiClient.fetchState(settings.baseUrl, token)
            } catch (e: Exception) {
                if (e.message?.contains("HTTP 401") == true) {
                    if (token == db.loadToken()) db.clearAuth()
                    return RepoResult.Error("Sitzung abgelaufen. Bitte erneut anmelden.")
                }
                throw e
            }
            db.saveSnapshot(state)
            RepoResult.Live(state)
        } catch (e: Exception) {
            RepoResult.Error(e.message ?: "Verbindung zum Backend fehlgeschlagen.")
        }
    }

    suspend fun login(settings: AppSettings, username: String, password: String, setupCode: String? = null): RepoResult<UserInfo> {
        return try {
            val auth = if (setupCode == null) {
                ApiClient.authLogin(settings.baseUrl, username, password, settings.deviceId, settings.deviceName)
            } else {
                ApiClient.authFirstAdmin(settings.baseUrl, username, password, setupCode)
            }
            if (auth.ok && !auth.token.isNullOrBlank() && auth.user != null) {
                db.saveAuth(auth.token, auth.user)
                RepoResult.Live(auth.user, message = "Angemeldet als ${auth.user.displayName}.")
            } else {
                RepoResult.Error(auth.error ?: "Anmeldung fehlgeschlagen.")
            }
        } catch (e: Exception) {
            RepoResult.Error(e.message ?: "Netzwerkfehler bei Anmeldung.")
        }
    }

    suspend fun logout(settings: AppSettings) {
        val token = db.loadToken()
        if (!token.isNullOrBlank()) {
            runCatching { ApiClient.authLogout(settings.baseUrl, token) }
        }
        db.clearAuth()
    }

    suspend fun testHealth(baseUrl: String): RepoResult<HealthResponse> {
        return try {
            val h = ApiClient.checkHealth(baseUrl)
            RepoResult.Live(h, message = backendHealthSummary(h))
        } catch (e: CancellationException) {
            throw e
        } catch (e: HealthReplyFailure) {
            RepoResult.Error(e.message ?: "Serverantwort konnte nicht geprüft werden.")
        } catch (e: IllegalArgumentException) {
            RepoResult.Error("Verbindungstest fehlgeschlagen. Prüfe die HTTPS-Adresse und die Serverantwort.")
        } catch (e: Exception) {
            RepoResult.Error("Verbindungstest fehlgeschlagen. Prüfe Erreichbarkeit, TLS und Serveradresse.")
        }
    }

    suspend fun flushSyncQueue(settings: AppSettings): RepoResult<VillaStateResponse> {
        val pending = db.getPendingMutations()
        if (pending.isEmpty()) {
            return ensureSessionAndRefresh(settings)
        }
        return try {
            val token = db.loadToken() ?: return RepoResult.Error("Anmeldung erforderlich.")
            val resp = ApiClient.syncBatch(settings.baseUrl, token, pending)
            if (resp.ok) {
                db.removeMutationsById(resp.appliedIds)
                val state = resp.toVillaState()
                db.saveSnapshot(state)
                RepoResult.Live(state, message = "${resp.appliedIds.size} Element(e) erfolgreich synchronisiert.")
            } else {
                RepoResult.Error("Synchronisierung vom Server abgelehnt.")
            }
        } catch (e: Exception) {
            if (e.message?.contains("HTTP 401") == true) {
                db.clearAuth()
                return RepoResult.Error("Sitzung abgelaufen. Bitte erneut anmelden.")
            }
            pending.forEach { db.markMutationFailed(it.clientMutationId, e.message ?: "Netzwerkfehler") }
            RepoResult.Error(e.message ?: "Synchronisierung fehlgeschlagen.")
        }
    }

    suspend fun executeMutation(
        settings: AppSettings,
        currentState: VillaStateResponse,
        endpoint: String,
        payloadWithoutMutationId: Map<String, Any?>,
        descriptionDe: String,
    ): RepoResult<VillaStateResponse> {
        val mutationId = "mut-${UUID.randomUUID().toString().take(12)}"
        val token = db.loadToken() ?: return RepoResult.Error("Anmeldung erforderlich.")

        val jsonPayload = buildJsonObject {
            put("client_mutation_id", mutationId)
            payloadWithoutMutationId.forEach { (k, v) ->
                when (v) {
                    null -> Unit
                    is String -> put(k, v)
                    is Int -> put(k, v)
                    is Long -> put(k, v)
                    is Double -> put(k, v)
                    is Boolean -> put(k, v)
                    else -> put(k, v.toString())
                }
            }
        }.toString()

        return try {
            val resp = ApiClient.postMutation(settings.baseUrl, token, endpoint, jsonPayload)
            val newState = resp.state ?: currentState
            db.saveSnapshot(newState)
            RepoResult.Live(newState, message = resp.message, trace = resp.trace)
        } catch (e: Exception) {
            val message = e.message ?: "Backend nicht erreichbar."
            if (message.contains("HTTP 401")) {
                db.clearAuth()
                return RepoResult.Error("Sitzung abgelaufen. Bitte erneut anmelden.")
            }
            if (Regex("HTTP [45]\\d\\d").containsMatchIn(message)) {
                return RepoResult.Error(message)
            }
            db.enqueueMutation(endpoint, jsonPayload, descriptionDe, mutationId)
            RepoResult.OfflineQueued(
                data = currentState,
                message = "Offline gespeichert: „$descriptionDe“ in der Sync-Warteschlange; noch nicht ausgeführt.",
            )
        }
    }
}
