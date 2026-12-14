package com.villacomputer.app

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.junit4.createComposeRule
import com.villacomputer.app.data.BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT
import com.villacomputer.app.model.AppSettings
import com.villacomputer.app.model.UserInfo
import com.villacomputer.app.model.VillaStateResponse
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.screens.SettingsScreen
import com.villacomputer.app.ui.theme.VillaComputerTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w390dp-h844dp")
class BackendHealthSettingsSwitchTest {
    @get:Rule val compose = createComposeRule()

    @Test fun rejectedSwitchExplainsLogoutAndKeepsDraftWithoutDispatching() {
        val old = "https://old.example.test"
        val draft = "https://new.example.test"
        val state = mutableStateOf(
            VillaUiState(VillaStateResponse(), AppSettings(baseUrl = old), UserInfo(username = "tester")),
        )
        val checks = mutableListOf<String>()
        var syncs = 0
        var logouts = 0
        compose.setContent {
            VillaComputerTheme {
                SettingsScreen(
                    ui = state.value,
                    onUpdateSettings = { update ->
                        val current = state.value
                        val candidate = update(current.settings)
                        if (current.user != null && candidate.baseUrl != current.settings.baseUrl) {
                            false
                        } else {
                            state.value = current.copy(settings = candidate)
                            true
                        }
                    },
                    onTestHealth = { checks.add(it) },
                    onFlushSync = { syncs++ },
                    onLogin = { _, _, _ -> },
                    onLogout = {
                        logouts++
                        state.value = state.value.copy(user = null)
                    },
                )
            }
        }

        val list = compose.onNodeWithTag("villa-settings")
        list.performScrollToNode(hasTestTag("backend-address"))
        compose.onNodeWithTag("backend-address").performTextReplacement(draft)
        list.performScrollToNode(hasTestTag("connection-sync"))
        compose.onNodeWithTag("connection-sync").performClick()
        list.performScrollToNode(hasTestTag("backend-address"))
        compose.onNodeWithText(BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT).assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(old, state.value.settings.baseUrl)
            assertEquals(0, checks.size)
            assertEquals(0, syncs)
            assertEquals(0, logouts)
        }

        list.performScrollToNode(hasContentDescription("Abmelden"))
        compose.onNodeWithContentDescription("Abmelden").performClick()
        list.performScrollToNode(hasTestTag("backend-address"))
        compose.onNodeWithText(BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT).assertDoesNotExist()
        compose.onNodeWithText(draft).assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(old, state.value.settings.baseUrl)
            assertEquals(0, checks.size)
            assertEquals(1, logouts)
        }
        list.performScrollToNode(hasTestTag("connection-check"))
        compose.onNodeWithTag("connection-check").performClick()
        compose.runOnIdle {
            assertEquals(draft, state.value.settings.baseUrl)
            assertEquals(listOf(draft), checks)
            assertEquals(0, syncs)
        }
    }
}
