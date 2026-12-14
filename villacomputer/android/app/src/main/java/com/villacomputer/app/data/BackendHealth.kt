package com.villacomputer.app.data

import com.villacomputer.app.model.HealthResponse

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
