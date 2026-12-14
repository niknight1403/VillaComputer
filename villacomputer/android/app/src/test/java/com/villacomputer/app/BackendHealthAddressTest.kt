package com.villacomputer.app

import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotFocused
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextReplacement
import com.villacomputer.app.ui.screens.BackendAddressField
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class BackendHealthAddressTest {
    @get:Rule val compose = createComposeRule()

    @Test fun nextMovesToDeviceNameWithoutLosingTheDraft() {
        val draft = mutableStateOf("https://old.example.test")
        compose.setContent {
            MaterialTheme {
                Column {
                    BackendAddressField(draft.value) { draft.value = it }
                    OutlinedTextField("PC-01", {}, modifier = Modifier.testTag("device-name"))
                }
            }
        }
        compose.onNodeWithText("HTTPS-Adresse ohne Pfad oder Zugangsdaten eingeben.").assertIsDisplayed()
        val field = compose.onNodeWithTag("backend-address")
        field.performClick()
        field.assertIsFocused()
        field.performTextReplacement("https://new.example.test")
        compose.runOnIdle { assertEquals("https://new.example.test", draft.value) }
        field.performImeAction()
        field.assertIsNotFocused()
        compose.onNodeWithTag("device-name").assertIsFocused()
        compose.runOnIdle { assertEquals("https://new.example.test", draft.value) }
    }
}
