package com.villacomputer.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import com.villacomputer.app.ui.screens.ConnectionActions
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w320dp-h720dp")
class BackendHealthLayoutTest {
    @get:Rule val compose = createComposeRule()

    private fun render(checking: Boolean) {
        compose.setContent {
            val density = LocalDensity.current.density
            CompositionLocalProvider(LocalDensity provides Density(density, 1.8f)) {
                MaterialTheme {
                    Box(Modifier.width(280.dp)) {
                        ConnectionActions(checking, "Backend erreichbar. Schema 1.1 ist zu alt.", {}, {})
                    }
                }
            }
        }
    }

    @Test fun actionsStackAtLargeFontAndStatusHasLiveRegion() {
        render(false)
        val check = compose.onNodeWithTag("connection-check").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        val sync = compose.onNodeWithTag("connection-sync").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        assertTrue(check.getUnclippedBoundsInRoot().bottom < sync.getUnclippedBoundsInRoot().top)
        compose.onNodeWithText("Backend erreichbar. Schema 1.1 ist zu alt.").assertIsDisplayed()
        compose.onNode(
            SemanticsMatcher.expectValue(SemanticsProperties.LiveRegion, LiveRegionMode.Polite),
        ).assertIsDisplayed()
    }

    @Test fun cannotStartSecondConnectionCheckWhileBusy() {
        render(true)
        compose.onNodeWithTag("connection-check").assertIsNotEnabled()
        compose.onNodeWithTag("connection-sync").assertIsNotEnabled()
        compose.onNodeWithText("Server wird geprüft …").assertIsDisplayed()
    }
}
