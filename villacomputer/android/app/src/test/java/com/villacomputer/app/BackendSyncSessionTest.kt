package com.villacomputer.app

import com.villacomputer.app.data.RepoResult
import com.villacomputer.app.data.syncInCurrentSession
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class BackendSyncSessionTest {
    private class State {
        var token = "old-session"
        var applied = 0
        var cleared = 0
        var failed = 0

        suspend fun run(send: suspend () -> String): RepoResult<String> = syncInCurrentSession(
            token = token,
            currentToken = { token },
            send = send,
            applyReply = { applied++; RepoResult.Live(it) },
            clearSession = { cleared++; token = "" },
            recordFailure = { failed++ },
        )

        fun untouched() = assertEquals(listOf(0, 0, 0), listOf(applied, cleared, failed))
    }

    @Test fun lateUnauthorizedDoesNotClearNewLogin() = runBlocking {
        val state = State()
        val result = state.run {
            state.token = "new-session"
            throw IOException("HTTP 401: denied")
        }
        assertEquals("new-session", state.token)
        assertTrue(result is RepoResult.Error)
        state.untouched()
    }

    @Test fun lateSuccessOrNetworkFailureCannotMutateNewSession() = runBlocking {
        for (error in listOf(false, true)) {
            val state = State()
            val result = state.run {
                state.token = "new-session"
                if (error) throw IOException("network unavailable")
                "old reply"
            }
            assertTrue(result is RepoResult.Error)
            state.untouched()
        }
    }

    @Test fun cancelledRequestDoesNotConsumeRetryOrClearSession() {
        val state = State()
        assertThrows(CancellationException::class.java) {
            runBlocking { state.run { throw CancellationException("screen left") } }
        }
        state.untouched()
    }

    @Test fun currentSessionStillClassifiesSuccess401AndNetworkFailure() = runBlocking {
        val state = State()
        assertEquals(RepoResult.Live("response"), state.run { "response" })
        val network = state.run { throw IOException("internal transport text") }
        assertEquals(RepoResult.Error("Synchronisierung fehlgeschlagen. Lokale Aufträge bleiben gespeichert."), network)
        assertEquals(1, state.failed)
        assertEquals(0, state.cleared)
        assertTrue(state.run { throw IOException("HTTP 401: denied") } is RepoResult.Error)
        assertEquals(1, state.cleared)
        assertEquals(1, state.applied)
    }
}
