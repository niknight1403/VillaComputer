package com.villacomputer.app

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.villacomputer.app.data.InfinityPlan
import com.villacomputer.app.data.InfinityPlanTask
import com.villacomputer.app.ui.screens.InfinityPlanEvidence
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class InfinityPlanLayoutTest {
    @get:Rule val compose = createComposeRule()

    @Test fun waitingAuditShowsDependencyWithoutReleaseOrSuccessClaim() {
        val plan = InfinityPlan("audit-1", ".", "worker-a", false, 0, 1730000000, true,
            listOf(
                InfinityPlanTask(1, "step-1", "Tool Hunter", emptyList(), "QUEUED", "QUEUED", 0, null),
                InfinityPlanTask(2, "step-2", "Quality Supervisor", listOf(1), "WAITING_DEPENDENCY", "QUEUED", 0, null),
            ), false)
        compose.setContent {
            MaterialTheme { Column(Modifier.width(280.dp).verticalScroll(rememberScrollState())) { InfinityPlanEvidence(plan) } }
        }
        compose.onNodeWithText("Globale Auftragsannahme ist zusätzlich pausiert.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("2. Quality Supervisor: Wartet auf Schritt 1").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Audit nicht abgeschlossen.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Beide Audit-Schritte laut Server erfolgreich.").assertDoesNotExist()
        compose.onNodeWithText("Release-Freigabe: nein. Pausieren beendet keine laufenden Aufträge.").performScrollTo().assertIsDisplayed()
    }

    @Test fun completeAuditShowsEvidenceButStillNoRelease() {
        val hash = "a".repeat(64)
        val plan = InfinityPlan("audit-2", "project", "worker-a", true, 1, 1730000000, false,
            listOf(
                InfinityPlanTask(1, "step-1", "Tool Hunter", emptyList(), "SUCCEEDED", "SUCCEEDED", 1, hash),
                InfinityPlanTask(2, "step-2", "Quality Supervisor", listOf(1), "SUCCEEDED", "SUCCEEDED", 1, "b".repeat(64)),
            ), true)
        compose.setContent {
            MaterialTheme { Column(Modifier.width(280.dp).verticalScroll(rememberScrollState())) { InfinityPlanEvidence(plan) } }
        }
        compose.onNodeWithText("Server-Beleg SHA-256: $hash").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Beide Audit-Schritte laut Server erfolgreich.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Release-Freigabe: nein. Pausieren beendet keine laufenden Aufträge.").performScrollTo().assertIsDisplayed()
    }
}
