package com.villacomputer.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.villacomputer.app.model.ComputeJob
import com.villacomputer.app.ui.screens.SelectedJobContent
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class SelectedJobContentTest {
    @get:Rule val compose = createComposeRule()

    @Test fun changingJobSnapshotNeverOffersActionsForRemovedJob() {
        val job = ComputeJob("job-fixture", "Testauftrag", "TEST", "HOCH", "LÄUFT", checkpointId = "ck-fixture")
        val snapshot = mutableStateOf(listOf(job))
        val calls = mutableListOf<String>()
        compose.setContent {
            MaterialTheme {
                SelectedJobContent(
                    snapshot.value, job.id,
                    onJobAction = { _, action -> calls.add(action) },
                    onHandoffCheckpoint = { checkpoint, _ -> calls.add(checkpoint) },
                )
            }
        }
        compose.onNodeWithText("Pausieren").assertExists()
        compose.onNodeWithText("Checkpoint ck-fixture übernehmen").assertExists()
        compose.runOnIdle { snapshot.value = listOf(job.copy(status = "PAUSIERT")) }
        compose.onNodeWithText("Fortsetzen").assertExists()
        compose.onNodeWithText("Pausieren").assertDoesNotExist()
        compose.runOnIdle { snapshot.value = listOf(job.copy(id = "other-fixture")) }
        compose.onNodeWithText("Dieser Job ist in der aktuellen Auftragsliste nicht mehr verfügbar.").assertIsDisplayed()
        for (text in listOf("Testauftrag", "Fortsetzen", "Abbrechen", "Checkpoint ck-fixture übernehmen")) {
            compose.onNodeWithText(text).assertDoesNotExist()
        }
        compose.runOnIdle { check(calls.isEmpty()) }
    }
}
