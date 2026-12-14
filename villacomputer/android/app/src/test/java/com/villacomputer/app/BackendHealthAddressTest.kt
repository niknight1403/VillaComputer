package com.villacomputer.app

import androidx.compose.material3.MaterialTheme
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

    @Test fun doneEndsEditingWithoutLosingTheDraft() {
        val draft = mutableStateOf("https://old.example.test")
        compose.setContent {
            MaterialTheme { BackendAddressField(draft.value) { draft.value = it } }
        }
        compose.onNodeWithText("HTTPS-Adresse ohne Pfad oder Zugangsdaten eingeben.").assertIsDisplayed()
        val field = compose.onNodeWithTag("backend-address")
        field.performClick()
        field.assertIsFocused()
        field.performTextReplacement("https://new.example.test")
        compose.runOnIdle { assertEquals("https://new.example.test", draft.value) }
        field.performImeAction()
        field.assertIsNotFocused()
        compose.runOnIdle { assertEquals("https://new.example.test", draft.value) }
    }
}
