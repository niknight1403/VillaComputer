package com.villacomputer.app

import com.villacomputer.app.ui.ManualSyncGate
import com.villacomputer.app.ui.DashboardRefreshGate
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ManualSyncGateTest {
    @Test fun overlappingManualTriggersAreNotQueued() = runBlocking {
        withTimeout(3000) {
            val gate = ManualSyncGate()
            val entered = CompletableDeferred<Unit>()
            val finish = CompletableDeferred<Unit>()
            var calls = 0
            val first = launch {
                assertTrue(gate.runIfIdle {
                    calls++
                    entered.complete(Unit)
                    finish.await()
                })
            }
            try {
                entered.await()
                assertFalse(gate.runIfIdle { calls++ })
                assertEquals(1, calls)
            } finally {
                finish.complete(Unit)
            }
            first.join()
            assertTrue(gate.runIfIdle { calls++ })
            assertEquals(2, calls)
        }
    }

    @Test fun cancellationReleasesTheGate() = runBlocking {
        withTimeout(3000) {
            val gate = ManualSyncGate()
            val entered = CompletableDeferred<Unit>()
            val task = launch {
                gate.runIfIdle {
                    entered.complete(Unit)
                    CompletableDeferred<Unit>().await()
                }
            }
            entered.await()
            task.cancelAndJoin()
            assertTrue(gate.runIfIdle {})
        }
    }

    @Test fun overlappingDashboardTriggersForSameSessionAreIgnored() = runBlocking {
        withTimeout(3000) {
            val gate = DashboardRefreshGate()
            val entered = CompletableDeferred<Unit>()
            val finish = CompletableDeferred<Unit>()
            val task = launch { gate.runIfIdleFor("same") { entered.complete(Unit); finish.await() } }
            entered.await()
            assertFalse(gate.runIfIdleFor("same") { error("duplicate refresh") })
            finish.complete(Unit)
            task.join()
            assertTrue(gate.runIfIdleFor("same") { assertTrue(it()) })
        }
    }

    @Test fun newDashboardSessionSupersedesOldAndOldCannotClearNewGate() = runBlocking {
        withTimeout(3000) {
            val gate = DashboardRefreshGate()
            val oldEntered = CompletableDeferred<Unit>()
            val oldFinish = CompletableDeferred<Unit>()
            val newEntered = CompletableDeferred<Unit>()
            val newFinish = CompletableDeferred<Unit>()
            val old = launch {
                gate.runIfIdleFor("old") { current ->
                    oldEntered.complete(Unit)
                    oldFinish.await()
                    assertFalse(current())
                }
            }
            oldEntered.await()
            val new = launch {
                assertTrue(gate.runIfIdleFor("new") { current ->
                    newEntered.complete(Unit)
                    newFinish.await()
                    assertTrue(current())
                })
            }
            newEntered.await()
            oldFinish.complete(Unit)
            old.join()
            assertFalse(gate.runIfIdleFor("new") { error("new gate was cleared by old session") })
            newFinish.complete(Unit)
            new.join()
        }
    }

    @Test fun cancelledDashboardPollReleasesItsRefreshGate() = runBlocking {
        withTimeout(3000) {
            val gate = DashboardRefreshGate()
            val entered = CompletableDeferred<Unit>()
            val task = launch { gate.runIfIdleFor(null) { entered.complete(Unit); CompletableDeferred<Unit>().await() } }
            entered.await()
            task.cancelAndJoin()
            assertTrue(gate.runIfIdleFor(null) { assertTrue(it()) })
        }
    }
}
