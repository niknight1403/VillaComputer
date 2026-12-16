package com.villacomputer.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.villacomputer.app.model.EphemeralRunner
import com.villacomputer.app.ui.screens.RunnersScreen
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class RunnerPrivacyTest {
    @get:Rule val compose = createComposeRule()

    @Test fun runnerListKeepsCredentialOutOfVisibleAndAccessibilityText() {
        val synthetic = "fixture-only-synthetic-credential"
        val runner = EphemeralRunner(
            id = "runner-1", platform = "Test", runnerName = "Testrechner",
            gpuSpec = "CPU", registeredToken = synthetic,
        )
        compose.setContent {
            MaterialTheme {
                RunnersScreen(listOf(runner), onRegisterRunner = { _, _, _, _ -> },
                    onHeartbeat = { _, _ -> })
            }
        }
        compose.onNodeWithText("Testrechner").assertIsDisplayed()
        compose.onNodeWithText("Heartbeat").assertIsDisplayed()
        compose.onNodeWithText("Runner-Token", useUnmergedTree = true).assertDoesNotExist()
        compose.onNodeWithText(synthetic, substring = true, useUnmergedTree = true).assertDoesNotExist()
    }
}
