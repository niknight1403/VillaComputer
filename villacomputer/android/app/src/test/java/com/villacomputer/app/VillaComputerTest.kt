package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.SeedData
import com.villacomputer.app.data.VillaLocalDatabase
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class VillaComputerTest {

    @Test
    fun mainActivityLaunchesWithoutCrashing() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).setup()
        assertNotNull(controller.get())
    }

    @Test
    fun sqliteOfflineCacheAndSyncQueueWork() {
        val context = RuntimeEnvironment.getApplication()
        val db = VillaLocalDatabase(context)
        val snap = SeedData.initialSnapshot(1797206000L)
        db.saveSnapshot(snap)

        val loaded = db.loadSnapshot()
        assertNotNull(loaded)
        assertEquals(snap.nodes.size, loaded?.nodes?.size)
        assertEquals(snap.jobs.size, loaded?.jobs?.size)

        val item = db.enqueueMutation(
            endpoint = "/api/v1/jobs/action",
            payloadJson = """{"job_id":"job-9041","action":"pause"}""",
            descriptionDe = "Job pausieren (job-9041)",
            mutationId = "mut-test-1",
        )
        assertEquals("mut-test-1", item.clientMutationId)
        assertEquals(1, db.getPendingMutations().size)

        db.markMutationFailed("mut-test-1", "Timeout")
        val failed = db.getPendingMutations().first()
        assertEquals("FAILED", failed.status)
        assertEquals(1, failed.retryCount)

        db.removeMutationsById(listOf("mut-test-1"))
        assertTrue(db.getPendingMutations().isEmpty())
    }

    @Test
    fun offlineQueueKeepsFifoAndRetryStateAcrossDatabaseReopen() {
        val context = RuntimeEnvironment.getApplication()
        val firstPayload = """{"job_id":"test-local","action":"pause"}"""
        val secondPayload = """{"job_id":"test-local","action":"resume"}"""
        val db = VillaLocalDatabase(context)
        val first = db.enqueueMutation("/api/v1/jobs/action", firstPayload, "Pause", "test-fifo-a")
        db.enqueueMutation("/api/v1/jobs/action", secondPayload, "Fortsetzen", "test-fifo-b")
        db.markMutationFailed(first.clientMutationId, "Test-Timeout")
        db.close()

        val reopened = VillaLocalDatabase(context)
        try {
            val before = reopened.getPendingMutations()
            assertEquals(listOf("test-fifo-a", "test-fifo-b"), before.map { it.clientMutationId })
            assertEquals("FAILED", before[0].status)
            assertEquals(1, before[0].retryCount)
            assertEquals("Test-Timeout", before[0].lastError)
            assertEquals(before[0], reopened.enqueueMutation("/api/v1/jobs/action", firstPayload, "Pause", "test-fifo-a"))
            assertThrows(IllegalArgumentException::class.java) {
                reopened.enqueueMutation("/api/v1/jobs/action", secondPayload, "Konflikt", "test-fifo-a")
            }
            assertEquals(before, reopened.getPendingMutations())
            reopened.removeMutationsById(listOf("test-fifo-a"))
            assertEquals(listOf(before[1]), reopened.getPendingMutations())
        } finally {
            reopened.close()
        }
    }

    @Test
    fun syncAcknowledgementOnlyRemovesCurrentRowsFromItsOwnBatch() {
        val context = RuntimeEnvironment.getApplication()
        VillaLocalDatabase(context).use { db ->
            fun enqueue(id: String) = db.enqueueMutation("/api/v1/jobs/action", """{"action":"pause"}""", "Test", id)
            val sent = enqueue("sent")
            val unconfirmed = enqueue("unconfirmed")
            val later = enqueue("queued-later")
            val batch = listOf(sent, unconfirmed)
            assertEquals(0, db.acknowledgeSyncBatch(batch, emptyList()))
            assertEquals(0, db.acknowledgeSyncBatch(batch, listOf("queued-later", "unknown")))
            assertEquals(listOf(sent, unconfirmed, later), db.getPendingMutations())

            assertEquals(1, db.acknowledgeSyncBatch(batch, listOf("sent", "sent", "queued-later", "unknown")))
            assertEquals(listOf(unconfirmed, later), db.getPendingMutations())

            val newer = enqueue("sent")
            assertNotEquals(sent.id, newer.id)
            assertEquals(0, db.acknowledgeSyncBatch(batch, listOf("sent")))
            assertEquals(listOf(unconfirmed, later, newer), db.getPendingMutations())
        }
    }

    @Test
    fun apiRouteUrlBuildsCorrectly() {
        val url = ApiClient.buildRouteUrl("https://villacomputer-api-production.up.railway.app/", "/api/v1/state")
        assertEquals("https://villacomputer-api-production.up.railway.app/api.php?route=%2Fapi%2Fv1%2Fstate", url)
        val logoutUrl = ApiClient.buildRouteUrl("https://villacomputer-api-production.up.railway.app", "/api/v1/auth/logout")
        assertEquals("https://villacomputer-api-production.up.railway.app/api.php?route=%2Fapi%2Fv1%2Fauth%2Flogout", logoutUrl)
    }

    @Test
    fun settingsPersistThemeAndRefreshInterval() {
        val context = RuntimeEnvironment.getApplication()
        val db = VillaLocalDatabase(context)
        val updated = db.loadSettings().copy(darkTheme = false, refreshIntervalSeconds = 30, deviceName = "Pixel-Konsole")
        db.saveSettings(updated)
        val reloaded = db.loadSettings()
        assertFalse(reloaded.darkTheme)
        assertEquals(30, reloaded.refreshIntervalSeconds)
        assertEquals("Pixel-Konsole", reloaded.deviceName)
    }

    @Test
    fun offlineBaselineContainsNoUnverifiedProductionState() {
        val snapshot = SeedData.initialSnapshot(1797206000L)
        assertEquals(0, snapshot.summary.nodesTotal)
        assertEquals(0, snapshot.summary.jobsRunning)
        assertTrue(snapshot.nodes.isEmpty())
        assertTrue(snapshot.jobs.isEmpty())
        assertTrue(snapshot.cascadeProviders.isEmpty())
        assertTrue(snapshot.ephemeralRunners.isEmpty())
        assertTrue(snapshot.checkpoints.isEmpty())
    }
}
