package com.villacomputer.app

import com.villacomputer.app.data.RepoResult
import com.villacomputer.app.data.loginInCurrentContext
import com.villacomputer.app.data.mutationInCurrentSession
import com.villacomputer.app.data.refreshInCurrentSession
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

    @Test fun oldDashboardRefreshDoesNotReplaceNewSessionCache() = runBlocking {
        var current: String? = "old-session"
        var cache = "existing snapshot"
        val result = refreshInCurrentSession("old-session", { current }, {
            current = "new-session"
            "stale snapshot"
        }, { cache = it }, { error("must not clear session") })
        assertTrue(result is RepoResult.Error)
        assertEquals("new-session", current)
        assertEquals("existing snapshot", cache)
    }

    @Test fun cancelledDashboardRefreshNeverWritesSnapshotOrClearsSession() {
        assertThrows(CancellationException::class.java) {
            runBlocking {
                refreshInCurrentSession<String>("same", { "same" }, { throw CancellationException() },
                    { error("must not save") }, { error("must not clear session") })
            }
        }
    }

    @Test fun currentDashboardRefreshPersistsAndLateUnauthorizedDoesNotClearNewLogin() = runBlocking {
        var current: String? = "old-session"
        var cache = ""
        val live = refreshInCurrentSession("old-session", { current }, { "live snapshot" },
            { cache = it }, { error("must not clear session") })
        assertEquals(RepoResult.Live("live snapshot"), live)
        val late = refreshInCurrentSession<String>("old-session", { current }, {
            current = "new-session"
            throw IOException("HTTP 401: denied")
        }, { cache = it }, { error("must not clear session") })
        assertTrue(late is RepoResult.Error)
        assertEquals("new-session", current)
        assertEquals("live snapshot", cache)
    }

    @Test fun loginResultFromOldOriginIsNotSaved() = runBlocking {
        var origin = "https://first.example"
        var saved: String? = null
        val result = loginInCurrentContext(
            origin, null, { origin }, { null },
            request = { origin = "https://other.example"; "old-origin-token" },
            apply = { saved = it; RepoResult.Live(it) },
        )
        assertTrue(result is RepoResult.Error)
        assertNull(saved)
    }

    @Test fun loginResultDoesNotOverwriteASessionThatAppearedDuringRequest() = runBlocking {
        val origin = "https://first.example"
        var token: String? = null
        val result = loginInCurrentContext(
            origin, null, { origin }, { token },
            request = { token = "newer-token"; "stale-token" },
            apply = { token = it; RepoResult.Live(it) },
        )
        assertTrue(result is RepoResult.Error)
        assertEquals("newer-token", token)
    }

    @Test fun matchingOriginLoginSavesOnceAndCancellationNeverSaves() = runBlocking {
        val origin = "https://first.example"
        var saves = 0
        val result = loginInCurrentContext(
            origin, null, { origin }, { null },
            request = { "current-token" }, apply = { saves++; RepoResult.Live(it) },
        )
        assertEquals(RepoResult.Live("current-token"), result)
        try {
            loginInCurrentContext<String, String>(
                origin, null, { origin }, { null },
                request = { throw CancellationException("view closed") },
                apply = { saves++; RepoResult.Live(it) },
            )
            fail("Cancellation must propagate")
        } catch (_: CancellationException) {}
        assertEquals(1, saves)
    }

    @Test fun staleMutationDoesNotSaveClearOrEnqueue() = runBlocking {
        for (failure in listOf(null, IOException("HTTP 401: denied"), IOException("offline"))) {
            var current = true
            val result = mutationInCurrentSession<String, String>(
                isCurrent = { current },
                send = {
                    current = false
                    if (failure != null) throw failure
                    "old"
                },
                applyReply = { error("must not save stale snapshot") },
                clearSession = { error("must not clear new session") },
                enqueueOffline = { error("must not queue stale mutation") },
            )
            assertTrue(result is RepoResult.Error)
        }
    }

    @Test fun cancelledMutationDoesNotEnqueue() {
        assertThrows(CancellationException::class.java) {
            runBlocking {
                mutationInCurrentSession<String, String>(
                    isCurrent = { true },
                    send = { throw CancellationException("stopped") },
                    applyReply = { error("must not save") },
                    clearSession = { error("must not clear") },
                    enqueueOffline = { error("must not queue") },
                )
            }
        }
    }

    @Test fun currentMutationPreservesSuccessAuthAndOfflineOutcomes() = runBlocking {
        val calls = mutableListOf<String>()
        suspend fun run(failure: Exception?) = mutationInCurrentSession(
            isCurrent = { true },
            send = { if (failure != null) throw failure else "state" },
            applyReply = { calls.add("saved"); RepoResult.Live(it) },
            clearSession = { calls.add("cleared") },
            enqueueOffline = { calls.add("queued"); RepoResult.OfflineQueued("state", "offline") },
        )
        assertTrue(run(null) is RepoResult.Live)
        assertTrue(run(IOException("HTTP 401: denied")) is RepoResult.Error)
        assertTrue(run(IOException("timeout")) is RepoResult.OfflineQueued)
        assertTrue(run(IOException("HTTP 503: unavailable")) is RepoResult.Error)
        assertTrue(run(IllegalArgumentException("bad response")) is RepoResult.Error)
        assertEquals(listOf("saved", "cleared", "queued"), calls)
    }
}
