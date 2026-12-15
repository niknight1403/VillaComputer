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
import com.villacomputer.app.ui.screens.DiagnosticJobRow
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
}
