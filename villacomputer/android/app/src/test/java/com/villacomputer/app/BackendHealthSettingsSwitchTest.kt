package com.villacomputer.app

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.junit4.createComposeRule
import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT
import com.villacomputer.app.data.RepoResult
import com.villacomputer.app.data.probeBackendHealth
import com.villacomputer.app.model.AppSettings
import com.villacomputer.app.model.UserInfo
import com.villacomputer.app.model.VillaStateResponse
import com.villacomputer.app.ui.VillaUiState
import com.villacomputer.app.ui.screens.SettingsScreen
import com.villacomputer.app.ui.theme.VillaComputerTheme
import java.net.InetAddress
import java.net.Proxy
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w390dp-h844dp")
class BackendHealthSettingsSwitchTest {
    @get:Rule val compose = createComposeRule()

    @Test fun explicitServerSwitchTimesOutAndRecoversAgainstIsolatedHttpsServers() {
        val loopback = InetAddress.getByName("127.0.0.1")
        val certificate = HeldCertificate.Builder().addSubjectAlternativeName("127.0.0.1").build()
        val serverTls = HandshakeCertificates.Builder().heldCertificate(certificate).build()
        val clientTls = HandshakeCertificates.Builder().addTrustedCertificate(certificate.certificate).build()
        // Only this test client trusts the fixture certificate. Hostname checks remain enabled.
        val client = ApiClient.http.newBuilder()
            .sslSocketFactory(clientTls.sslSocketFactory(), clientTls.trustManager)
            .proxy(Proxy.NO_PROXY)
            .retryOnConnectionFailure(false)
            .readTimeout(1, TimeUnit.SECONDS)
            .build()
        MockWebServer().use { previous ->
            MockWebServer().use { target ->
                for (server in listOf(previous, target)) {
                    server.useHttps(serverTls.sslSocketFactory(), false)
                    server.start(loopback, 0)
                }
                target.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
                target.enqueue(
                    MockResponse().setHeader("Content-Type", "application/json").setBody(
                        """{"ok":true,"service":"VillaComputer Backend","schema_version":"1.3","sqlite_driver":"pdo_sqlite","capabilities":{}}""",
                    ),
                )
                assertSwitch(previous, target) { url ->
                    when (val result = runBlocking { probeBackendHealth(url, client) }) {
                        is RepoResult.Live -> requireNotNull(result.message)
                        is RepoResult.Error -> result.message
                        is RepoResult.OfflineQueued -> error("A status check must not queue work")
                    }
                }
            }
        }
    }

    private fun assertSwitch(previous: MockWebServer, target: MockWebServer, probe: (String) -> String) {
        val old = "https://127.0.0.1:${previous.port}"
        val draft = "https://127.0.0.1:${target.port}"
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
                    onTestHealth = { url ->
                        checks.add(url)
                        state.value = state.value.copy(backendCheckMessage = probe(url))
                    },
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
            assertEquals(0, previous.requestCount)
            assertEquals(0, target.requestCount)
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
        val timeout = "Zeitüberschreitung. Prüfe das Netzwerk und versuche es erneut."
        list.performScrollToNode(hasText(timeout))
        compose.onNodeWithText(timeout).assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(draft, state.value.settings.baseUrl)
            assertEquals(listOf(draft), checks)
            assertEquals(0, syncs)
            assertEquals(0, previous.requestCount)
            assertEquals(1, target.requestCount)
        }

        list.performScrollToNode(hasTestTag("connection-check"))
        compose.onNodeWithTag("connection-check").performClick()
        val recovered = "Backend erreichbar. Schema 1.3 erkannt. Anmeldung und Worker wurden nicht geprüft."
        list.performScrollToNode(hasText(recovered))
        compose.onNodeWithText(recovered).assertIsDisplayed()
        compose.onNodeWithText(timeout).assertDoesNotExist()
        compose.runOnIdle {
            assertEquals(listOf(draft, draft), checks)
            assertEquals(0, previous.requestCount)
            assertEquals(2, target.requestCount)
        }
        repeat(2) {
            val request = requireNotNull(target.takeRequest(2, TimeUnit.SECONDS))
            assertEquals("GET", request.method)
            assertEquals("/api/v1/health", request.requestUrl?.queryParameter("route"))
            assertNull(request.getHeader("Authorization"))
            assertNull(request.getHeader("Cookie"))
        }
    }
}
