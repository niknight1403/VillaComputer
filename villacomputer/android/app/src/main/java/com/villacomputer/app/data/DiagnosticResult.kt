package com.villacomputer.app.data

import com.villacomputer.app.model.WorkerHeartbeat
import com.villacomputer.app.model.WorkerJob
import com.villacomputer.app.model.WorkerStatus
import java.io.IOException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

internal data class DiagnosticReading(
    val cpuCount: Long,
    val memoryMb: Long,
    val capturedAt: Long,
    val cpuPct: Long?,
    val availableMb: Long?,
)

private fun JsonObject.number(name: String): Long? =
    (get(name) as? JsonPrimitive)?.takeUnless { it.isString }?.longOrNull

internal fun WorkerJob.diagnosticReading(): DiagnosticReading? {
    if (kind != "diagnostics" || status != "completed") return null
    val raw = output?.takeIf { it.isNotBlank() && it.length <= 8192 } ?: return null
    val obj = try {
        Json.parseToJsonElement(raw) as? JsonObject ?: return null
    } catch (e: SerializationException) {
        return null
    }
    val cpu = obj.number("cpu_count")?.takeIf { it in 1L..65536L } ?: return null
    val memory = obj.number("memory_mb")?.takeIf { it in 0L..2147483647L } ?: return null
    val time = obj.number("timestamp")?.takeIf { it in 1L..253402300799L } ?: return null
    val cpuPct = obj.number("cpu_pct")?.takeIf { it in 0L..100L }
    val available = obj.number("available_mb")?.takeIf { memory > 0L && it in 0L..memory }
    return DiagnosticReading(cpu, memory, time, cpuPct, available)
}

internal fun diagnosticQueueId(raw: String): Long {
    val obj = Json.parseToJsonElement(raw) as? JsonObject
        ?: throw IllegalStateException("Diagnose wurde nicht bestätigt.")
    val id = obj.number("id")
    check(obj["ok"] == JsonPrimitive(true) && obj["status"] == JsonPrimitive("queued") && id != null && id > 0) {
        "Diagnose wurde nicht bestätigt."
    }
    return id
}

internal fun diagnosticQueueMessage(result: Result<Long>): String {
    val id = result.getOrNull()?.takeIf { it > 0L }
    return if (id != null) "Diagnose #$id wartet auf einen Rechner."
    else "Diagnose nicht bestätigt. Bitte zuerst die Auftragsliste prüfen."
}

internal enum class DiagnosticAvailability {
    NO_AUTHORIZED_WORKER, NO_RECENT_HEARTBEAT, PAUSED, UNKNOWN, REPORTED_READY,
}

internal fun diagnosticAvailability(
    workers: List<WorkerHeartbeat>, nowSec: Long, snapshotSec: Long = nowSec,
): DiagnosticAvailability {
    val allowed = workers.filter { it.acceptsJobs }
    if (allowed.isEmpty()) return DiagnosticAvailability.NO_AUTHORIZED_WORKER
    val current = allowed.filter { it.recentlyReported(nowSec, snapshotSec) }
    if (current.isEmpty()) return DiagnosticAvailability.NO_RECENT_HEARTBEAT
    if (current.any { it.paused == false }) return DiagnosticAvailability.REPORTED_READY
    if (current.all { it.paused == true }) return DiagnosticAvailability.PAUSED
    return DiagnosticAvailability.UNKNOWN
}

internal data class WorkerRefreshSnapshot(val status: WorkerStatus?, val receivedMs: Long, val error: String?)

internal fun workerRefreshSnapshot(
    previousStatus: WorkerStatus?,
    previousReceivedMs: Long,
    result: Result<WorkerStatus>,
    receivedMs: Long,
): WorkerRefreshSnapshot = result.fold(
    onSuccess = { WorkerRefreshSnapshot(it, receivedMs, null) },
    onFailure = { failure ->
        val httpCode = Regex("^HTTP ([45][0-9]{2}):").find(failure.message.orEmpty())
            ?.groupValues?.get(1)?.toIntOrNull()
        val keep = failure is IOException && (httpCode == null || httpCode in 500..599)
        val message = when {
            httpCode == 401 || httpCode == 403 -> "Kein Zugriff auf den Worker-Status."
            failure is IOException -> "Worker-Status konnte nicht aktualisiert werden."
            else -> "Ungültige Worker-Antwort."
        }
        WorkerRefreshSnapshot(previousStatus.takeIf { keep }, if (keep && previousStatus != null) previousReceivedMs else 0L, message)
    },
)

internal fun completedDiagnosticHistory(status: WorkerStatus?): List<WorkerJob> =
    status?.jobs.orEmpty().filter { it.diagnosticReading() != null }.take(5)

internal fun workerErrorAfterDashboardConnection(
    wasOnline: Boolean, isOnline: Boolean, status: WorkerStatus?, previousError: String?,
): String? = previousError ?: if (!wasOnline && isOnline && status != null) {
    "Verbindung wieder da. Warte auf einen neuen Worker-Status."
} else null

internal fun canControlWorkers(
    role: String?, isOnline: Boolean, isSigningOut: Boolean, status: WorkerStatus?, error: String?,
): Boolean = role == "admin" && isOnline && !isSigningOut && status != null && error == null
