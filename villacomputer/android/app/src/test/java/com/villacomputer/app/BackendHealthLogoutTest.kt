package com.villacomputer.app

import com.villacomputer.app.data.BackendLogoutResult
import com.villacomputer.app.data.backendLogoutMessage
import com.villacomputer.app.data.completeBackendLogout
import java.io.IOException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class BackendHealthLogoutTest {
    @Test fun confirmedRevocationClearsLocalSession() = runBlocking {
        val calls = mutableListOf<String>()
        val result = completeBackendLogout("fixture", { calls.add("revoke $it"); true }, { calls.add("clear") })
        assertEquals(BackendLogoutResult.SERVER_CONFIRMED, result)
        assertEquals(listOf("revoke fixture", "clear"), calls)
    }

    @Test fun offlineOrRefusedRevocationIsNotReportedAsConfirmed() = runBlocking {
        for (handler in listOf<suspend (String) -> Boolean>({ throw IOException() }, { false })) {
            var cleared = false
            val result = completeBackendLogout("fixture", handler, { cleared = true })
            assertTrue(cleared)
            assertEquals(BackendLogoutResult.SERVER_UNCONFIRMED, result)
            assertTrue(backendLogoutMessage(result).contains("nicht bestätigt"))
        }
    }

    @Test fun noLocalSessionAvoidsNetwork() = runBlocking {
        var cleared = false
        val result = completeBackendLogout(null, { fail("unexpected network"); false }, { cleared = true })
        assertEquals(BackendLogoutResult.NO_LOCAL_SESSION, result)
        assertTrue(cleared)
    }
}
