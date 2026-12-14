package com.villacomputer.app

import com.villacomputer.app.data.BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT
import com.villacomputer.app.data.INVALID_BACKEND_ADDRESS
import com.villacomputer.app.data.commitBackendAddress
import com.villacomputer.app.data.parseBackendOrigin
import org.junit.Assert.*
import org.junit.Test

class BackendHealthAddressValidationTest {
    @Test fun nonOriginsNeverReachStorageOrNetwork() {
        for (invalid in listOf(
            "example.test", "http://example.test", "https://user@example.test",
            "https://example.test/path", "https://example.test/a/..", "https://example.test/?x=yes",
            "https://example.test/#item", "https://example.test:0", "https://exa mple.test",
        )) {
            assertEquals(
                INVALID_BACKEND_ADDRESS,
                commitBackendAddress(invalid, "https://saved.example.test", { fail("unexpected save"); false },
                    { fail("unexpected request") }),
            )
        }
    }

    @Test fun appliedOriginIsUsedOnlyAfterStorageAcceptsIt() {
        val saved = "https://saved.example.test"
        val new = "https://new.example.test:8443/"
        val actions = mutableListOf<String>()
        assertEquals(8443, parseBackendOrigin(new)?.port)
        assertNull(commitBackendAddress("  $new ", saved, { actions.add("saved $it"); true },
            { actions.add("requested $it") }))
        assertEquals(listOf("saved $new", "requested $new"), actions)

        actions.clear()
        assertEquals(
            BACKEND_ADDRESS_CHANGE_REQUIRES_LOGOUT,
            commitBackendAddress(new, saved, { actions.add("refused $it"); false },
                { fail("refused settings must not dispatch") }),
        )
        assertEquals(listOf("refused $new"), actions)

        assertNull(commitBackendAddress("  ", saved, { assertEquals(saved, it); true },
            { assertEquals(saved, it) }))
    }
}
