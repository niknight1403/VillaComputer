package com.villacomputer.app.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import com.villacomputer.app.model.AppSettings
import com.villacomputer.app.model.LocalDbStats
import com.villacomputer.app.model.SyncQueueItem
import com.villacomputer.app.model.UserInfo
import com.villacomputer.app.model.VillaStateResponse
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.UUID

/**
 * Lokale SQLite-Datenbank als Offline-Fallback mit synchronisierbarer Warteschlange (sync_queue).
 */
class VillaLocalDatabase(context: Context) : SQLiteOpenHelper(
    context.applicationContext,
    DB_NAME,
    null,
    DB_VERSION,
) {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS app_kv (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS nodes_cache (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                cpu_pct INTEGER NOT NULL,
                gpu_pct INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS jobs_cache (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                progress_pct INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS sync_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_mutation_id TEXT UNIQUE NOT NULL,
                endpoint TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                description_de TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                retry_count INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                last_error TEXT NOT NULL DEFAULT ''
            )
            """.trimIndent()
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        onCreate(db)
    }

    private fun putKv(key: String, value: String) {
        val cv = ContentValues().apply {
            put("k", key)
            put("v", value)
            put("updated_at", System.currentTimeMillis() / 1000L)
        }
        writableDatabase.insertWithOnConflict("app_kv", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    private fun getKv(key: String): Pair<String, Long>? {
        readableDatabase.rawQuery("SELECT v, updated_at FROM app_kv WHERE k = ? LIMIT 1", arrayOf(key)).use { c ->
            if (c.moveToFirst()) {
                return c.getString(0) to c.getLong(1)
            }
        }
        return null
    }

    fun saveSnapshot(state: VillaStateResponse) {
        val raw = json.encodeToString(state)
        val db = writableDatabase
        db.beginTransaction()
        try {
            val now = System.currentTimeMillis() / 1000L
            val kv = ContentValues().apply {
                put("k", KEY_SNAPSHOT)
                put("v", raw)
                put("updated_at", now)
            }
            db.insertWithOnConflict("app_kv", null, kv, SQLiteDatabase.CONFLICT_REPLACE)

            db.delete("nodes_cache", null, null)
            state.nodes.forEach { n ->
                val cv = ContentValues().apply {
                    put("id", n.id)
                    put("name", n.name)
                    put("status", n.status)
                    put("cpu_pct", n.cpuPct)
                    put("gpu_pct", n.gpuPct)
                    put("updated_at", now)
                }
                db.insertWithOnConflict("nodes_cache", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }

            db.delete("jobs_cache", null, null)
            state.jobs.forEach { j ->
                val cv = ContentValues().apply {
                    put("id", j.id)
                    put("title", j.title)
                    put("priority", j.priority)
                    put("status", j.status)
                    put("progress_pct", j.progressPct)
                    put("updated_at", now)
                }
                db.insertWithOnConflict("jobs_cache", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun loadSnapshot(): VillaStateResponse? {
        val raw = getKv(KEY_SNAPSHOT)?.first ?: return null
        return runCatching { json.decodeFromString<VillaStateResponse>(raw) }.getOrNull()
    }

    fun saveAuth(token: String, user: UserInfo?) {
        putKv(KEY_TOKEN, TokenVault.encrypt(token))
        if (user != null) {
            putKv(KEY_USER, json.encodeToString(user))
        }
    }

    fun loadToken(): String? {
        val stored = getKv(KEY_TOKEN)?.first ?: return null
        val token = TokenVault.decrypt(stored)
        if (token.isNullOrBlank()) clearAuth()
        return token
    }

    fun loadUser(): UserInfo? {
        val raw = getKv(KEY_USER)?.first ?: return null
        return runCatching { json.decodeFromString<UserInfo>(raw) }.getOrNull()
    }

    fun clearAuth() {
        writableDatabase.delete("app_kv", "k IN (?, ?)", arrayOf(KEY_TOKEN, KEY_USER))
    }

    fun saveSettings(settings: AppSettings) {
        putKv(KEY_SETTINGS, json.encodeToString(settings))
    }

    fun loadSettings(): AppSettings {
        val raw = getKv(KEY_SETTINGS)?.first
        val parsed = raw?.let { runCatching { json.decodeFromString<AppSettings>(it) }.getOrNull() }
        if (parsed != null && parsed.deviceId.isNotBlank()) return parsed
        val generated = (parsed ?: AppSettings()).copy(
            deviceId = parsed?.deviceId?.takeIf { it.isNotBlank() }
                ?: "vc-android-${UUID.randomUUID().toString().take(8)}"
        )
        saveSettings(generated)
        return generated
    }

    fun enqueueMutation(
        endpoint: String,
        payloadJson: String,
        descriptionDe: String,
        mutationId: String = "mut-${UUID.randomUUID().toString().take(12)}",
    ): SyncQueueItem {
        val now = System.currentTimeMillis() / 1000L
        val cv = ContentValues().apply {
            put("client_mutation_id", mutationId)
            put("endpoint", endpoint)
            put("payload_json", payloadJson)
            put("description_de", descriptionDe)
            put("status", "PENDING")
            put("retry_count", 0)
            put("created_at", now)
            put("last_error", "")
        }
        val db = writableDatabase
        db.beginTransaction()
        try {
            val rowId = db.insertWithOnConflict("sync_queue", null, cv, SQLiteDatabase.CONFLICT_IGNORE)
            val queued = if (rowId != -1L) {
                SyncQueueItem(rowId, mutationId, endpoint, payloadJson, descriptionDe, "PENDING", 0, now, "")
            } else {
                db.rawQuery(
                    "SELECT $QUEUE_COLUMNS FROM sync_queue WHERE client_mutation_id = ?",
                    arrayOf(mutationId),
                ).use { cursor ->
                    check(cursor.moveToFirst()) { "Lokaler Auftrag konnte nicht gespeichert werden." }
                    val prior = cursor.toQueueItem()
                    require(prior.endpoint == endpoint && prior.payloadJson == payloadJson) {
                        "Die lokale Auftrags-ID gehört bereits zu einem anderen Auftrag."
                    }
                    prior
                }
            }
            db.setTransactionSuccessful()
            return queued
        } finally {
            db.endTransaction()
        }
    }

    private fun android.database.Cursor.toQueueItem() = SyncQueueItem(
        id = getLong(0),
        clientMutationId = getString(1),
        endpoint = getString(2),
        payloadJson = getString(3),
        descriptionDe = getString(4),
        status = getString(5),
        retryCount = getInt(6),
        createdAt = getLong(7),
        lastError = getString(8),
    )

    fun getPendingMutations(): List<SyncQueueItem> = readableDatabase.rawQuery(
        "SELECT $QUEUE_COLUMNS FROM sync_queue ORDER BY id ASC", null,
    ).use { cursor ->
        buildList { while (cursor.moveToNext()) add(cursor.toQueueItem()) }
    }

    fun markMutationFailed(mutationId: String, error: String) {
        writableDatabase.execSQL(
            "UPDATE sync_queue SET status = 'FAILED', retry_count = retry_count + 1, last_error = ? WHERE client_mutation_id = ?",
            arrayOf(error.take(200), mutationId),
        )
    }

    fun markSentMutationFailed(entry: SyncQueueItem, error: String) {
        writableDatabase.execSQL(
            "UPDATE sync_queue SET status = 'FAILED', retry_count = retry_count + 1, last_error = ? WHERE id = ? AND client_mutation_id = ?",
            arrayOf(error.take(200), entry.id, entry.clientMutationId),
        )
    }

    fun removeMutationsById(mutationIds: List<String>) {
        if (mutationIds.isEmpty()) return
        val placeholders = mutationIds.joinToString(",") { "?" }
        writableDatabase.delete("sync_queue", "client_mutation_id IN ($placeholders)", mutationIds.toTypedArray())
    }

    /**
     * A response can only acknowledge rows from the batch it answers.
     * Match the original SQLite row too, so a newly queued row with the
     * same client ID cannot be deleted by an older reply.
     */
    fun acknowledgeSyncBatch(sent: List<SyncQueueItem>, appliedIds: List<String>): Int {
        val accepted = appliedIds.toHashSet()
        if (accepted.isEmpty()) return 0
        val matching = sent.filter { it.clientMutationId in accepted }
        if (matching.isEmpty()) return 0
        val db = writableDatabase
        db.beginTransaction()
        try {
            val removed = matching.sumOf { entry ->
                db.delete("sync_queue", "id = ? AND client_mutation_id = ?",
                    arrayOf(entry.id.toString(), entry.clientMutationId))
            }
            db.setTransactionSuccessful()
            return removed
        } finally {
            db.endTransaction()
        }
    }

    fun getDbStats(): LocalDbStats {
        val snap = getKv(KEY_SNAPSHOT)
        var pending = 0
        var nodes = 0
        var jobs = 0
        readableDatabase.rawQuery("SELECT COUNT(*) FROM sync_queue", null).use { c ->
            if (c.moveToFirst()) pending = c.getInt(0)
        }
        readableDatabase.rawQuery("SELECT COUNT(*) FROM nodes_cache", null).use { c ->
            if (c.moveToFirst()) nodes = c.getInt(0)
        }
        readableDatabase.rawQuery("SELECT COUNT(*) FROM jobs_cache", null).use { c ->
            if (c.moveToFirst()) jobs = c.getInt(0)
        }
        return LocalDbStats(
            hasSnapshot = snap != null,
            lastSyncEpochSec = snap?.second ?: 0L,
            pendingSyncCount = pending,
            cachedNodeCount = nodes,
            cachedJobCount = jobs,
        )
    }

    companion object {
        private const val DB_NAME = "villacomputer_offline.db"
        private const val DB_VERSION = 1
        private const val QUEUE_COLUMNS =
            "id, client_mutation_id, endpoint, payload_json, description_de, status, retry_count, created_at, last_error"
        private const val KEY_SNAPSHOT = "last_state_json"
        private const val KEY_TOKEN = "auth_token"
        private const val KEY_USER = "user_json"
        private const val KEY_SETTINGS = "settings_json"
    }
}
