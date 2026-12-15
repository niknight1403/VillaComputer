package com.villacomputer.app.data

import com.villacomputer.app.model.WorkerHeartbeat
import com.villacomputer.app.model.WorkerJob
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

internal enum class DiagnosticAvailability {
    NO_AUTHORIZED_WORKER, NO_RECENT_HEARTBEAT, PAUSED, UNKNOWN, REPORTED_READY,
}

internal fun diagnosticAvailability(workers: List<WorkerHeartbeat>, nowSec: Long): DiagnosticAvailability {
    val allowed = workers.filter { it.acceptsJobs }
    if (allowed.isEmpty()) return DiagnosticAvailability.NO_AUTHORIZED_WORKER
    val current = allowed.filter { it.lastSeen > 0L && nowSec >= it.lastSeen && nowSec - it.lastSeen < 60L }
    if (current.isEmpty()) return DiagnosticAvailability.NO_RECENT_HEARTBEAT
    if (current.any { it.paused == false }) return DiagnosticAvailability.REPORTED_READY
    if (current.all { it.paused == true }) return DiagnosticAvailability.PAUSED
    return DiagnosticAvailability.UNKNOWN
}
