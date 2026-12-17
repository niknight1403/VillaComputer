package com.villacomputer.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToIndex
import com.villacomputer.app.model.LogEntry
import com.villacomputer.app.ui.screens.LogsScreen
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class LogTailFollowTest {
    @get:Rule val compose = createComposeRule()

    @Test fun liveTailFollowsRotatingSnapshotWithoutMovingPausedReader() {
        fun logs(first: Int) = (first until first + 30).map { n ->
            LogEntry(id = n.toLong(), source = "fixture", message = "Eintrag $n", createdAt = 1760000000L + n)
        }
        val snapshot = mutableStateOf(logs(1))
        compose.setContent {
            MaterialTheme { LogsScreen(snapshot.value, sourceFilter = null, onSourceFilterChange = {}) }
        }
        compose.onNodeWithText("Eintrag 30").assertIsDisplayed()
        compose.onNodeWithTag("logEntries").performScrollToIndex(3)
        compose.runOnIdle { snapshot.value = logs(2) }
        compose.onNodeWithText("Eintrag 31").assertIsDisplayed()

        compose.onNodeWithContentDescription("Neue Log-Einträge automatisch anzeigen").performClick()
        compose.onNodeWithTag("logEntries").performScrollToIndex(3)
        compose.runOnIdle { snapshot.value = logs(3) }
        compose.onNodeWithText("Eintrag 5").assertIsDisplayed()
        compose.onNodeWithText("Eintrag 32").assertDoesNotExist()
    }
}
