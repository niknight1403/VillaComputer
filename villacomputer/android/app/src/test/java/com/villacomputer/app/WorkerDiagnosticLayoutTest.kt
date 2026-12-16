package com.villacomputer.app

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.dp
import com.villacomputer.app.data.DiagnosticAvailability
import com.villacomputer.app.model.WorkerJob
import com.villacomputer.app.model.WorkerStatus
import com.villacomputer.app.ui.screens.DiagnosticJobRow
import com.villacomputer.app.ui.screens.ReadOnlyWorkerDiagnosticHistory
import com.villacomputer.app.ui.screens.WorkerDiagnosticAvailabilityNotice
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class WorkerDiagnosticLayoutTest {
    @get:Rule val compose = createComposeRule()

    @Test fun distinguishesQueueClaimAndCompletedMeasurementsWithoutShowingRawPayload() {
        val raw = """{"cpu_count":4,"memory_mb":8192,"timestamp":1760000000,"cpu_pct":16,"available_mb":4096}"""
        compose.setContent {
            MaterialTheme {
                Column(Modifier.width(280.dp)) {
                    DiagnosticJobRow(WorkerJob(1, "diagnostics", "queued", output = raw))
                    DiagnosticJobRow(WorkerJob(2, "diagnostics", "running", worker = "runner-test", output = raw))
                    DiagnosticJobRow(WorkerJob(3, "diagnostics", "completed", output = raw))
                    DiagnosticJobRow(WorkerJob(4, "diagnostics", "completed", output = "internal text"))
                }
            }
        }
        compose.onNodeWithText("Diagnose #1 · Wartet auf einen Rechner").assertIsDisplayed()
        compose.onNodeWithText("Diagnose #2 · Läuft").assertIsDisplayed()
        compose.onNodeWithText("Rechner: runner-test").assertIsDisplayed()
        compose.onNodeWithText("Diagnose #3 · Abgeschlossen").assertIsDisplayed()
        compose.onNodeWithText("4 logische CPUs · 8192 MiB RAM").assertIsDisplayed()
        compose.onNodeWithText("Gemessen:", substring = true).assertIsDisplayed()
        compose.onNodeWithText("CPU-Auslastung: 16 %").assertIsDisplayed()
        compose.onNodeWithText("Verfügbarer RAM: 4096 MiB").assertIsDisplayed()
        compose.onNodeWithText("Kein lesbares Diagnoseergebnis erhalten.").assertIsDisplayed()
        compose.onNodeWithText(raw).assertDoesNotExist()
        compose.onNodeWithText("internal text").assertDoesNotExist()
    }

    @Test fun completedTransportWithInvalidOutputDoesNotClaimVerifiedResult() {
        val raw = """{"cpu_count":"internal failure","timestamp":1760000000}"""
        compose.setContent {
            MaterialTheme {
                Column(Modifier.width(280.dp)) {
                    DiagnosticJobRow(WorkerJob(9, "diagnostics", "completed", worker = "runner-test", output = raw))
                }
            }
        }
        compose.onNodeWithText("Diagnose #9 · Beendet ohne bestätigtes Ergebnis").assertIsDisplayed()
        compose.onNodeWithText("Kein lesbares Diagnoseergebnis erhalten.").assertIsDisplayed()
        compose.onNodeWithText("Diagnose #9 · Abgeschlossen").assertDoesNotExist()
        compose.onNodeWithText(raw).assertDoesNotExist()
    }

    @Test fun showsWhyADiagnosticWaitsWithoutClaimingExecution() {
        compose.setContent {
            MaterialTheme {
                Column(Modifier.width(280.dp)) {
                    WorkerDiagnosticAvailabilityNotice(DiagnosticAvailability.PAUSED)
                    WorkerDiagnosticAvailabilityNotice(DiagnosticAvailability.REPORTED_READY)
                }
            }
        }
        compose.onNodeWithText("Aktuell gemeldete Rechner sind pausiert. Diagnosen warten in der Warteschlange.").assertIsDisplayed()
        compose.onNodeWithText("Ein Rechner meldet Auftragsannahme. Die Diagnose wartet bis zur Übernahme.").assertIsDisplayed()
        compose.onNodeWithText("Diagnose läuft").assertDoesNotExist()
    }

    @Test fun staleWorkerHistoryShowsOnlyMeasuredResultsAndNoWorkerActions() {
        val raw = """{"cpu_count":4,"memory_mb":8192,"timestamp":1760000000}"""
        val snapshot = WorkerStatus(true, 1760000000L, emptyList(), listOf(
            WorkerJob(1, "diagnostics", "running", output = raw),
            WorkerJob(2, "diagnostics", "completed", output = raw),
        ))
        compose.setContent {
            MaterialTheme { Column(Modifier.width(280.dp)) { ReadOnlyWorkerDiagnosticHistory(snapshot) } }
        }
        compose.onNodeWithText("Letzte bestätigte Diagnosewerte · nicht aktuell").assertIsDisplayed()
        compose.onNodeWithText("Diagnose #2 · Abgeschlossen").assertIsDisplayed()
        compose.onNodeWithText("Diagnose #1", substring = true).assertDoesNotExist()
        compose.onNodeWithText("Diagnose einreihen").assertDoesNotExist()
        compose.onNodeWithText("Rechner einladen").assertDoesNotExist()
    }
}
