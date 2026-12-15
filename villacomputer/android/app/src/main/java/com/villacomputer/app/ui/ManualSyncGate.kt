package com.villacomputer.app.ui

import kotlinx.coroutines.sync.Mutex

/** Ignore overlapping manual starts instead of queueing another network request. */
internal class ManualSyncGate {
    private val lock = Mutex()

    suspend fun runIfIdle(action: suspend () -> Unit): Boolean {
        if (!lock.tryLock()) return false
        try {
            action()
            return true
        } finally {
            lock.unlock()
        }
    }
}
