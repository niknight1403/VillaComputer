package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.data.diagnosticReading
import com.villacomputer.app.model.WorkerJob
import java.text.DateFormat
import java.util.Date
import java.util.Locale

@Composable
internal fun DiagnosticJobRow(job: WorkerJob) {
    val reading = job.diagnosticReading()
    val label = when (job.status) {
        "queued" -> "Wartet auf einen Rechner"
        "running" -> "Läuft"
        "completed" -> if (reading != null) "Abgeschlossen" else "Beendet ohne bestätigtes Ergebnis"
        else -> "Auftragsstatus unbekannt"
    }
    Column(Modifier.padding(vertical = 6.dp)) {
        Text("Diagnose #${job.id} · $label", fontWeight = FontWeight.Medium)
        if (job.status == "running" || job.status == "completed") {
            val worker = job.worker?.takeIf { it.matches(Regex("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")) }
            if (worker != null) Text("Rechner: $worker", fontSize = 12.sp)
        }
        if (reading != null) {
            val ram = if (reading.memoryMb > 0L) "${reading.memoryMb} MiB RAM" else "RAM nicht gemeldet"
            Text("${reading.cpuCount} logische CPUs · $ram", fontSize = 13.sp)
            val measured = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM, Locale.GERMANY)
                .format(Date(reading.capturedAt * 1000L))
            Text("Gemessen: $measured", fontSize = 12.sp)
            if (reading.cpuPct != null) Text("CPU-Auslastung: ${reading.cpuPct} %", fontSize = 12.sp)
            if (reading.availableMb != null) Text("Verfügbarer RAM: ${reading.availableMb} MiB", fontSize = 12.sp)
        } else if (job.status == "completed") {
            Text("Kein lesbares Diagnoseergebnis erhalten.", fontSize = 12.sp)
        }
    }
}
