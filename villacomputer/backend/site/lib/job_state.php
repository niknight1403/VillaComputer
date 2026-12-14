<?php
declare(strict_types=1);

/**
 * Durable job state machine for VillaComputer.
 *
 * Jobs change state only from authoritative worker events (lease, started,
 * progress, finished, cancel_ack). Client requests can only ask for a cancel
 * or a restart; they never set a terminal state themselves.
 *
 * States:
 *   QUEUED            waiting for a worker lease
 *   LEASED            a worker holds the lease but has not reported start
 *   RUNNING           the worker acknowledged start / progress
 *   CANCEL_REQUESTED  a cancel was asked for; the worker must acknowledge
 *   CANCELLED         worker acknowledged the cancel (terminal)
 *   SUCCEEDED         worker reported success (terminal)
 *   FAILED            worker reported failure or the attempts are used up (terminal)
 *
 * A restart is allowed only from CANCELLED or FAILED and creates a new attempt
 * in QUEUED. A lease that expires while LEASED or RUNNING returns the job to
 * QUEUED, or to FAILED when no attempts are left.
 */

const JOB_QUEUED = 'QUEUED';
const JOB_LEASED = 'LEASED';
const JOB_RUNNING = 'RUNNING';
const JOB_CANCEL_REQUESTED = 'CANCEL_REQUESTED';
const JOB_CANCELLED = 'CANCELLED';
const JOB_SUCCEEDED = 'SUCCEEDED';
const JOB_FAILED = 'FAILED';

const JOB_EVENT_LEASE = 'lease';
const JOB_EVENT_STARTED = 'started';
const JOB_EVENT_PROGRESS = 'progress';
const JOB_EVENT_FINISHED = 'finished';
const JOB_EVENT_CANCEL_ACK = 'cancel_ack';
const JOB_EVENT_EXPIRE = 'lease_expired';

final class JobTransitionException extends RuntimeException {}

/**
 * Pure transition function. Returns the next state or throws.
 * No I/O, so it can be tested without a database.
 */
function job_next_state(string $state, string $event, array $data = []): string {
    switch ($event) {
        case JOB_EVENT_LEASE:
            if ($state === JOB_QUEUED) return JOB_LEASED;
            break;
        case JOB_EVENT_STARTED:
            if ($state === JOB_LEASED) return JOB_RUNNING;
            if ($state === JOB_CANCEL_REQUESTED) return JOB_CANCEL_REQUESTED; // start arrived late; still cancelling
            break;
        case JOB_EVENT_PROGRESS:
            if ($state === JOB_RUNNING || $state === JOB_CANCEL_REQUESTED) return $state;
            break;
        case JOB_EVENT_FINISHED:
            if ($state === JOB_RUNNING || $state === JOB_LEASED) {
                return ($data['ok'] ?? false) === true ? JOB_SUCCEEDED : JOB_FAILED;
            }
            if ($state === JOB_CANCEL_REQUESTED) {
                // The process finished before the cancel reached it: keep the real outcome.
                return ($data['ok'] ?? false) === true ? JOB_SUCCEEDED : JOB_FAILED;
            }
            break;
        case JOB_EVENT_CANCEL_ACK:
            if ($state === JOB_CANCEL_REQUESTED) return JOB_CANCELLED;
            break;
        case JOB_EVENT_EXPIRE:
            if ($state === JOB_LEASED || $state === JOB_RUNNING || $state === JOB_CANCEL_REQUESTED) {
                $attemptsLeft = (int)($data['attempts_left'] ?? 0);
                return $attemptsLeft > 0 ? JOB_QUEUED : JOB_FAILED;
            }
            break;
    }
    throw new JobTransitionException("Invalid event '$event' in state '$state'");
}

/** Client intent: request cancel. Only active jobs can be cancelled. */
function job_request_cancel(string $state): string {
    if ($state === JOB_QUEUED) return JOB_CANCELLED;          // nothing running, safe to drop
    if ($state === JOB_LEASED || $state === JOB_RUNNING) return JOB_CANCEL_REQUESTED;
    throw new JobTransitionException("Cannot cancel a job in state '$state'");
}

/** Client intent: restart. Only terminal, unsuccessful-or-stopped jobs can restart. */
function job_request_restart(string $state, int $attemptsUsed, int $maxAttempts): string {
    if ($state !== JOB_CANCELLED && $state !== JOB_FAILED) {
        throw new JobTransitionException("Cannot restart a job in state '$state'");
    }
    if ($attemptsUsed >= $maxAttempts) {
        throw new JobTransitionException("No attempts left ($attemptsUsed of $maxAttempts used)");
    }
    return JOB_QUEUED;
}

/**
 * Durable store on PDO (SQLite). Every transition is written in one
 * transaction together with its event row, so a crash cannot leave a state
 * without its event. Duplicate event ids are ignored (idempotent delivery).
 */
final class JobStore {
    public function __construct(private PDO $pdo) {
        $this->pdo->exec(
            'CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                state TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                worker_id TEXT,
                lease_expires_at INTEGER,
                progress REAL NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL,
                owner_user_id INTEGER
            )'
        );
        // Databases created before owner_user_id existed get the column added.
        $columns = array_column($this->pdo->query('PRAGMA table_info(jobs)')->fetchAll(), 'name');
        if (!in_array('owner_user_id', $columns, true)) {
            $this->pdo->exec('ALTER TABLE jobs ADD COLUMN owner_user_id INTEGER');
        }
        $this->pdo->exec(
            'CREATE TABLE IF NOT EXISTS job_events (
                event_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES jobs(id),
                type TEXT NOT NULL,
                from_state TEXT NOT NULL,
                to_state TEXT NOT NULL,
                worker_id TEXT,
                created_at INTEGER NOT NULL
            )'
        );
    }

    public function create(string $jobId, int $maxAttempts, int $now, ?int $ownerUserId = null): void {
        $stmt = $this->pdo->prepare(
            'INSERT INTO jobs (id, state, attempts, max_attempts, updated_at, owner_user_id) VALUES (?, ?, 0, ?, ?, ?)'
        );
        $stmt->execute([$jobId, JOB_QUEUED, max(1, $maxAttempts), $now, $ownerUserId]);
    }

    /**
     * Jobs a user may see: admins see all, others only their own.
     * Jobs without an owner are visible to admins only.
     */
    public function listVisible(?int $userId, bool $isAdmin, int $limit = 100): array {
        if ($isAdmin) {
            $stmt = $this->pdo->prepare('SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?');
            $stmt->execute([$limit]);
        } else {
            $stmt = $this->pdo->prepare('SELECT * FROM jobs WHERE owner_user_id = ? ORDER BY updated_at DESC LIMIT ?');
            $stmt->execute([(int)$userId, $limit]);
        }
        return $stmt->fetchAll();
    }

    /**
     * Lease heartbeat from the lease holder. Extends the lease only; it is not a
     * state change, so it writes no transition event. An expired lease cannot be
     * revived: the expiry check puts the job back into the queue first.
     */
    public function heartbeat(string $jobId, string $workerId, int $now, int $leaseSeconds = 60): array {
        if ($leaseSeconds < 5 || $leaseSeconds > 3600) {
            throw new JobTransitionException('Lease length must be between 5 and 3600 seconds');
        }
        $job = $this->get($jobId);
        if ($job === null) {
            throw new JobTransitionException("Unknown job '$jobId'");
        }
        if (!in_array($job['state'], [JOB_LEASED, JOB_RUNNING, JOB_CANCEL_REQUESTED], true)) {
            throw new JobTransitionException("No lease to extend in state '{$job['state']}'");
        }
        if ((string)$job['worker_id'] !== $workerId) {
            throw new JobTransitionException('Heartbeat from a worker that does not hold the lease');
        }
        if ((int)$job['lease_expires_at'] < $now) {
            throw new JobTransitionException('Lease already expired');
        }
        $upd = $this->pdo->prepare('UPDATE jobs SET lease_expires_at = ?, updated_at = ? WHERE id = ? AND worker_id = ?');
        $upd->execute([$now + $leaseSeconds, $now, $jobId, $workerId]);
        return $this->get($jobId);
    }

    public function get(string $jobId): ?array {
        $stmt = $this->pdo->prepare('SELECT * FROM jobs WHERE id = ?');
        $stmt->execute([$jobId]);
        $row = $stmt->fetch();
        return $row === false ? null : $row;
    }

    /**
     * Apply a worker event. $eventId must be unique per delivery.
     * Returns the job row after the event. A repeated $eventId returns the
     * current row without changing anything.
     */
    public function applyWorkerEvent(string $eventId, string $jobId, string $type, string $workerId, int $now, array $data = []): array {
        $this->pdo->beginTransaction();
        try {
            $seen = $this->pdo->prepare('SELECT 1 FROM job_events WHERE event_id = ?');
            $seen->execute([$eventId]);
            $job = $this->get($jobId);
            if ($job === null) {
                throw new JobTransitionException("Unknown job '$jobId'");
            }
            if ($seen->fetchColumn() !== false) {
                $this->pdo->commit();
                return $job;
            }
            if ($type !== JOB_EVENT_EXPIRE && $job['state'] !== JOB_QUEUED && $job['worker_id'] !== $workerId) {
                throw new JobTransitionException('Event from a worker that does not hold the lease');
            }
            $from = (string)$job['state'];
            $to = job_next_state($from, $type, $data + [
                'attempts_left' => (int)$job['max_attempts'] - (int)$job['attempts'],
            ]);

            $leaseUntil = null;
            $workerOut = $job['worker_id'];
            $attempts = (int)$job['attempts'];
            $progress = (float)$job['progress'];
            if ($type === JOB_EVENT_LEASE) {
                $attempts++;
                $workerOut = $workerId;
                $leaseUntil = $now + (int)($data['lease_seconds'] ?? 60);
                $progress = 0.0;
            } elseif ($type === JOB_EVENT_PROGRESS) {
                $progress = max(0.0, min(1.0, (float)($data['progress'] ?? $progress)));
            } elseif ($to === JOB_QUEUED || $to === JOB_SUCCEEDED || $to === JOB_FAILED || $to === JOB_CANCELLED) {
                $workerOut = null;
            }

            $upd = $this->pdo->prepare(
                'UPDATE jobs SET state = ?, attempts = ?, worker_id = ?, lease_expires_at = ?, progress = ?, updated_at = ? WHERE id = ?'
            );
            $upd->execute([$to, $attempts, $workerOut, $leaseUntil, $progress, $now, $jobId]);

            $ev = $this->pdo->prepare(
                'INSERT INTO job_events (event_id, job_id, type, from_state, to_state, worker_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)'
            );
            $ev->execute([$eventId, $jobId, $type, $from, $to, $workerId, $now]);

            $this->pdo->commit();
            return $this->get($jobId);
        } catch (Throwable $e) {
            $this->pdo->rollBack();
            throw $e;
        }
    }

    /** Client-side intent: cancel or restart. */
    public function request(string $jobId, string $action, int $now): array {
        $this->pdo->beginTransaction();
        try {
            $job = $this->get($jobId);
            if ($job === null) {
                throw new JobTransitionException("Unknown job '$jobId'");
            }
            $from = (string)$job['state'];
            if ($action === 'cancel') {
                $to = job_request_cancel($from);
            } elseif ($action === 'restart') {
                $to = job_request_restart($from, (int)$job['attempts'], (int)$job['max_attempts']);
            } else {
                throw new JobTransitionException("Unknown action '$action'");
            }
            $upd = $this->pdo->prepare('UPDATE jobs SET state = ?, updated_at = ? WHERE id = ?');
            $upd->execute([$to, $now, $jobId]);
            $ev = $this->pdo->prepare(
                'INSERT INTO job_events (event_id, job_id, type, from_state, to_state, worker_id, created_at) VALUES (?, ?, ?, ?, ?, NULL, ?)'
            );
            $ev->execute([bin2hex(random_bytes(16)), $jobId, 'request_' . $action, $from, $to, $now]);
            $this->pdo->commit();
            return $this->get($jobId);
        } catch (Throwable $e) {
            $this->pdo->rollBack();
            throw $e;
        }
    }

    /** Expire leases whose worker went silent. Returns the number of jobs changed. */
    public function expireLeases(int $now): int {
        $stmt = $this->pdo->prepare(
            'SELECT id FROM jobs WHERE state IN (?, ?, ?) AND lease_expires_at IS NOT NULL AND lease_expires_at < ?'
        );
        $stmt->execute([JOB_LEASED, JOB_RUNNING, JOB_CANCEL_REQUESTED, $now]);
        $ids = $stmt->fetchAll(PDO::FETCH_COLUMN);
        foreach ($ids as $id) {
            $this->applyWorkerEvent(bin2hex(random_bytes(16)), (string)$id, JOB_EVENT_EXPIRE, '', $now);
        }
        return count($ids);
    }
}
