package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.backendHealthSummary
import com.villacomputer.app.model.HealthResponse
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.*
import org.junit.Test

class BackendHealthTest {
    private val current = HealthResponse(
        ok = true, service = "VillaComputer Backend", sqliteDriver = "pdo_sqlite",
        schemaVersion = "1.3", capabilities = JsonObject(emptyMap()),
    )

    @Test fun distinguishesLegacyFromCurrentAndUnknown() {
        assertTrue(backendHealthSummary(current.copy(schemaVersion = "1.1")).contains("1.1 ist zu alt"))
        assertTrue(backendHealthSummary(current).contains("Anmeldung und Worker wurden nicht geprüft"))
        assertTrue(backendHealthSummary(current.copy(schemaVersion = "1.10")).contains("1.10 erkannt"))
        assertTrue(backendHealthSummary(current.copy(schemaVersion = "v1.3")).contains("nicht bestätigt"))
        assertTrue(backendHealthSummary(current.copy(capabilities = null)).contains("Kompatibilität nicht bestätigt"))
        assertTrue(backendHealthSummary(current.copy(sqliteDriver = "unavailable")).contains("nicht bestätigt"))
        assertTrue(backendHealthSummary(current.copy(service = "Other")).contains("kein funktionsfähiges"))
    }

    @Test fun storedAddressesAreCheckedForAllApiRoutes() {
        for (invalid in listOf("http://example.test", "https://example.test:", "https://example.test/a/..",
            "https://user@example.test", "https://%65xample.test", "https://example.test?")) {
            assertThrows(IllegalArgumentException::class.java) {
                ApiClient.buildRouteUrl(invalid, "/api/v1/auth/login")
            }
        }
        assertEquals("https://example.test:8443/api.php?route=%2Fapi%2Fv1%2Fjobs",
            ApiClient.buildRouteUrl(" HTTPS://Example.test:8443/ ", "api/v1/jobs"))
    }

    @Test fun requestUsesOnlyCredentialFreeHttpsGet() {
        val request = ApiClient.healthRequest("https://example.test/")
        assertEquals("GET", request.method)
        assertEquals("/api.php", request.url.encodedPath)
        assertEquals("/api/v1/health", request.url.queryParameter("route"))
        assertNull(request.header("Authorization"))
        assertNull(request.body)
        for (invalid in listOf("http://example.test", "https://u:p@example.test", "https://example.test/sub",
                "https://example.test/?x=1", "https://example.test/#x")) {
            assertThrows(IllegalArgumentException::class.java) { ApiClient.healthRequest(invalid) }
        }
    }
}
