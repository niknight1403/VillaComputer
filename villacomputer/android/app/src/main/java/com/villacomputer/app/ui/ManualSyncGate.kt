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

/** One dashboard refresh for the active session; a new session need not wait for an old reply. */
internal class DashboardRefreshGate {
    private class Ticket(val session: String?)
    private val monitor = Any()
    private var active: Ticket? = null

    suspend fun runIfIdleFor(session: String?, action: suspend (() -> Boolean) -> Unit): Boolean {
        val ticket = synchronized(monitor) {
            val current = active
            if (current != null && current.session == session) return false
            Ticket(session).also { active = it }
        }
        try {
            action { synchronized(monitor) { active === ticket } }
            return true
        } finally {
            synchronized(monitor) {
                if (active === ticket) active = null
            }
        }
    }
}
