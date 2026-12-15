package com.villacomputer.app

import com.villacomputer.app.ui.ManualSyncGate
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
}
