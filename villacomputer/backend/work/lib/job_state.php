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

require_once __DIR__ . '/infinity_policy.php';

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
const JOB_EVENT_REQUEUE = 'requeue';

// Error classification reported by a worker with a failure.
const JOB_ERROR_TRANSIENT = 'transient'; // worth another attempt
const JOB_ERROR_FATAL = 'fatal';         // retrying cannot help

const JOB_SCHEMA_VERSION = 2;

/** Job kinds are open-ended slugs; dispatch is decided by worker capability. */
function job_kind_valid(string $kind): bool {
    return (bool)preg_match('/^[a-z][a-z0-9_]{0,31}$/D', $kind);
}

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
            // A process that finished before the cancel reached it keeps its real
            // outcome; that is why CANCEL_REQUESTED is handled the same way.
            if ($state === JOB_RUNNING || $state === JOB_LEASED || $state === JOB_CANCEL_REQUESTED) {
                if (($data['ok'] ?? false) === true) {
                    return JOB_SUCCEEDED;
                }
                // Only an explicitly transient failure is retried. An unclassified
                // failure keeps the original behaviour and ends the job as failed.
                if (($data['error_class'] ?? '') === JOB_ERROR_TRANSIENT
                    && (int)($data['attempts_left'] ?? 0) > 0) {
                    return JOB_QUEUED;
                }
                return JOB_FAILED;
            }
            break;
        case JOB_EVENT_CANCEL_ACK:
            if ($state === JOB_CANCEL_REQUESTED) return JOB_CANCELLED;
            break;
        case JOB_EVENT_EXPIRE:
            // Never hand a cancellation back to a later worker. This ends the
            // lease, not a claim that the old host process has been killed.
            if ($state === JOB_CANCEL_REQUESTED) return JOB_CANCELLED;
            if ($state === JOB_LEASED || $state === JOB_RUNNING) {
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
                owner_user_id INTEGER,
                kind TEXT NOT NULL DEFAULT \'generic\',
                payload TEXT NOT NULL DEFAULT \'{}\',
                result TEXT,
                result_hash TEXT,
                error_class TEXT,
                error_message TEXT,
                dead_lettered_at INTEGER,
                checkpoint_seq INTEGER NOT NULL DEFAULT 0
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
        $this->migrate();
        vc_infinity_schema($this->pdo);
        $this->pdo->exec("CREATE TABLE IF NOT EXISTS infinity_plans (
            id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, target_worker TEXT NOT NULL,
            project TEXT NOT NULL, created_at INTEGER NOT NULL, paused INTEGER NOT NULL DEFAULT 0 CHECK(paused IN (0,1)),
            revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS infinity_plan_tasks (
            plan_id TEXT NOT NULL REFERENCES infinity_plans(id), step INTEGER NOT NULL CHECK(step IN (1,2)),
            job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id), PRIMARY KEY(plan_id,step)
        );");
        $this->pdo->exec("CREATE TABLE IF NOT EXISTS optimization_dispatch_history (
            revision INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL CHECK(action IN ('apply','rollback')),
            previous_limit INTEGER,
            new_limit INTEGER,
            source_job_id TEXT NOT NULL REFERENCES jobs(id),
            report_hash TEXT NOT NULL,
            rule TEXT NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id),
            changed_at INTEGER NOT NULL
        )");
    }

    /** Null limit preserves the previous unrestricted generic dispatch. */
    public function fileAnalysisLimit(): ?int {
        $row = $this->pdo->query('SELECT new_limit FROM optimization_dispatch_history ORDER BY revision DESC LIMIT 1')->fetch();
        return !$row || $row['new_limit'] === null ? null : (int)$row['new_limit'];
    }

    /** Existing compute intake controls must also govern generic leases. */
    private function computeTableExists(string $table): bool {
        $q = $this->pdo->prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?");
        $q->execute([$table]);
        return (bool)$q->fetchColumn();
    }

    private function workerPaused(string $worker): bool {
        if (!$this->computeTableExists('vc_intake')) return false;
        $q = $this->pdo->prepare('SELECT paused FROM vc_intake WHERE worker=?');
        $q->execute([$worker]);
        return (int)$q->fetchColumn() === 1;
    }

    /** Only fresh, reported host pressure may defer file-analysis admission. */
    private function workerUnderPressure(string $worker, int $now): bool {
        if (getenv('VC_RESOURCE_AWARE_DISPATCH') !== '1' ||
            !$this->computeTableExists('vc_workers') || !$this->computeTableExists('vc_worker_metrics')) {
            return false;
        }
        $q = $this->pdo->prepare('SELECT last_seen, cpu_pct, memory_mb, available_mb
            FROM vc_workers LEFT JOIN vc_worker_metrics USING(worker) WHERE worker=?');
        $q->execute([$worker]);
        $row = $q->fetch();
        if (!$row || (int)$row['last_seen'] < $now - 60 || (int)$row['last_seen'] > $now) return false;
        return ($row['cpu_pct'] !== null && (int)$row['cpu_pct'] >= 90) ||
            ($row['available_mb'] !== null && (int)$row['memory_mb'] > 0 &&
             10 * (int)$row['available_mb'] <= (int)$row['memory_mb']);
    }

    private function fileAnalysisAtCapacity(): bool {
        $limit = $this->fileAnalysisLimit();
        if ($limit === null) return false;
        $count = (int)$this->pdo->query("SELECT COUNT(*) FROM jobs
            WHERE kind = 'file_analysis' AND state IN ('LEASED','RUNNING','CANCEL_REQUESTED')")->fetchColumn();
        return $count >= $limit;
    }

    /**
     * Additive migration to schema version 2. A database that already holds
     * rows is copied with VACUUM INTO and the copy is verified (integrity check,
     * table presence, row counts) before a single column is added. If any of
     * that fails the migration is refused instead of risking the only copy.
     *
     * @return string|null path of the verified backup, null for a fresh database
     */
    public function migrate(): ?string {
        $columns = array_column($this->pdo->query('PRAGMA table_info(jobs)')->fetchAll(), 'name');
        $wanted = [
            'kind' => "TEXT NOT NULL DEFAULT 'generic'",
            'payload' => "TEXT NOT NULL DEFAULT '{}'",
            'result' => 'TEXT',
            'result_hash' => 'TEXT',
            'error_class' => 'TEXT',
            'error_message' => 'TEXT',
            'dead_lettered_at' => 'INTEGER',
            'checkpoint_seq' => 'INTEGER NOT NULL DEFAULT 0',
        ];
        $missing = [];
        foreach ($wanted as $name => $declaration) {
            if (!in_array($name, $columns, true)) {
                $missing[$name] = $declaration;
            }
        }
        $hasCheckpoints = (bool)$this->pdo->query(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='job_checkpoints'"
        )->fetchColumn();
        if ($missing === [] && $hasCheckpoints) {
            return null;
        }

        $backup = $this->backupBeforeMigration();

        foreach ($missing as $name => $declaration) {
            $this->pdo->exec("ALTER TABLE jobs ADD COLUMN $name $declaration");
        }
        $this->pdo->exec(
            'CREATE TABLE IF NOT EXISTS job_checkpoints (
                job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                data TEXT NOT NULL,
                worker_id TEXT,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (job_id, seq)
            )'
        );
        $this->pdo->exec('CREATE TABLE IF NOT EXISTS job_migrations (
            version INTEGER PRIMARY KEY,
            applied_at INTEGER NOT NULL,
            backup TEXT
        )');
        $this->pdo->prepare('INSERT OR REPLACE INTO job_migrations (version, applied_at, backup) VALUES (?, ?, ?)')
            ->execute([JOB_SCHEMA_VERSION, time(), $backup]);
        return $backup;
    }

    /**
     * Copy the live database before a schema change and prove the copy is usable.
     * Returns null when there is no file to protect (fresh or in-memory database).
     */
    private function backupBeforeMigration(): ?string {
        $file = '';
        foreach ($this->pdo->query('PRAGMA database_list') as $row) {
            if (($row['name'] ?? '') === 'main') {
                $file = (string)($row['file'] ?? '');
            }
        }
        if ($file === '' || !is_file($file)) {
            return null;
        }
        $dir = dirname($file);
        if (!is_writable($dir)) {
            throw new RuntimeException('Migration abgelehnt: das Backup-Verzeichnis ist nicht beschreibbar.');
        }
        $target = $file . '.pre-job-v' . JOB_SCHEMA_VERSION . '.' . gmdate('YmdHis') . '-' . bin2hex(random_bytes(4)) . '.bak';
        $this->pdo->prepare('VACUUM INTO ?')->execute([$target]);
        @chmod($target, 0600);
        if (!is_file($target) || filesize($target) === 0) {
            throw new RuntimeException('Migration abgelehnt: es wurde kein Backup geschrieben.');
        }

        $verify = new PDO('sqlite:' . $target, null, null, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        ]);
        try {
            $integrity = (string)$verify->query('PRAGMA integrity_check')->fetchColumn();
            if ($integrity !== 'ok') {
                throw new RuntimeException('Migration abgelehnt: die Integritätsprüfung des Backups ist fehlgeschlagen.');
            }
            $tables = array_column($verify->query("SELECT name FROM sqlite_master WHERE type='table'")->fetchAll(), 'name');
            foreach (['jobs', 'job_events'] as $table) {
                if (!in_array($table, $tables, true)) {
                    throw new RuntimeException("Migration abgelehnt: im Backup fehlt die Tabelle $table.");
                }
                $source = (int)$this->pdo->query("SELECT COUNT(*) FROM $table")->fetchColumn();
                $copy = (int)$verify->query("SELECT COUNT(*) FROM $table")->fetchColumn();
                if ($source !== $copy) {
                    throw new RuntimeException("Migration abgelehnt: Zeilenzahl in $table weicht ab.");
                }
            }
        } finally {
            $verify = null;
        }
        return $target;
    }

    /** Exact Astra model can spend existing credits; never silently replay it. */
    private static function isCreditJob(array $job): bool {
        if (($job['kind'] ?? '') !== 'llm_inference') return false;
        $payload = $job['payload'] ?? null;
        if (is_string($payload)) $payload = json_decode($payload, true);
        return is_array($payload) && ($payload['model'] ?? null) === 'gpt-6.3-astra';
    }

    public function create(
        string $jobId,
        int $maxAttempts,
        int $now,
        ?int $ownerUserId = null,
        string $kind = 'generic',
        array $payload = []
    ): void {
        if (!job_kind_valid($kind)) {
            throw new JobTransitionException("Invalid job kind '$kind'");
        }
        if (self::isCreditJob(['kind' => $kind, 'payload' => $payload]) && $maxAttempts !== 1) {
            throw new JobTransitionException('Astra credit jobs require exactly one attempt');
        }
        if (!vc_infinity_payload_valid($kind, $payload, $maxAttempts)) {
            throw new JobTransitionException('Invalid Infinity job payload or attempt budget');
        }
        $encoded = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if ($encoded === false || strlen($encoded) > 16384) {
            throw new JobTransitionException('Job payload must be JSON under 16 KiB');
        }
        $stmt = $this->pdo->prepare(
            'INSERT INTO jobs (id, state, attempts, max_attempts, updated_at, owner_user_id, kind, payload)
             VALUES (?, ?, 0, ?, ?, ?, ?, ?)'
        );
        if (vc_infinity_kind($kind)) {
            $this->pdo->exec('BEGIN IMMEDIATE');
            try {
                if (vc_infinity_policy($this->pdo)['paused']) throw new JobTransitionException('Infinity intake paused');
                $stmt->execute([$jobId, JOB_QUEUED, max(1, $maxAttempts), $now, $ownerUserId, $kind, $encoded]);
                $this->pdo->exec('COMMIT');
            } catch (Throwable $e) { $this->pdo->exec('ROLLBACK'); throw $e; }
        } else {
            $stmt->execute([$jobId, JOB_QUEUED, max(1, $maxAttempts), $now, $ownerUserId, $kind, $encoded]);
        }
    }

    /** Fixed, admin-authorized two-step plan. No arbitrary roles, commands or
     * external providers. Both jobs target one individually enrolled worker. */
    public function createInfinityPlan(string $id, string $project, string $worker, int $actor, int $now): array {
        if (!preg_match('/^[A-Za-z0-9_-]{1,64}$/D', $id) || !vc_infinity_project($project)
            || !preg_match('/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/D', $worker)) {
            throw new JobTransitionException('Invalid audit plan');
        }
        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            if (vc_infinity_policy($this->pdo)['paused']) throw new JobTransitionException('Infinity intake paused');
            $access = $this->pdo->prepare("SELECT 1 FROM vc_access WHERE worker=? AND access='individual'");
            $access->execute([$worker]);
            if (!$access->fetchColumn()) throw new JobTransitionException('Individually enrolled worker required');
            $exists = $this->pdo->prepare('SELECT 1 FROM infinity_plans WHERE id=?');
            $exists->execute([$id]);
            if ($exists->fetchColumn()) throw new JobTransitionException('Plan already exists');
            $this->pdo->prepare('INSERT INTO infinity_plans(id,owner_id,target_worker,project,created_at) VALUES (?,?,?,?,?)')
                ->execute([$id,$actor,$worker,$project,$now]);
            // Same transaction as plan creation; no nested JobStore::create transaction.
            $insert = $this->pdo->prepare('INSERT INTO jobs(id,state,attempts,max_attempts,updated_at,owner_user_id,kind,payload) VALUES(?,?,0,1,?,?,?,?)');
            $link = $this->pdo->prepare('INSERT INTO infinity_plan_tasks(plan_id,step,job_id) VALUES(?,?,?)');
            foreach ([1=>['tool_forge_audit',['project'=>$project]],2=>['sandbox_run',['project'=>$project,'profile'=>'python-syntax']]] as $step=>$task) {
                $jobId = 'iplan-' . bin2hex(random_bytes(16));
                $insert->execute([$jobId,JOB_QUEUED,$now,$actor,$task[0],json_encode($task[1],JSON_THROW_ON_ERROR)]);
                $link->execute([$id,$step,$jobId]);
            }
            $this->pdo->exec('COMMIT');
        } catch (Throwable $e) { $this->pdo->exec('ROLLBACK'); throw $e; }
        return $this->infinityPlan($id);
    }

    private function infinityTask(string $jobId): ?array {
        $query = $this->pdo->prepare('SELECT t.plan_id,t.step,p.target_worker,p.paused FROM infinity_plan_tasks t JOIN infinity_plans p ON p.id=t.plan_id WHERE t.job_id=?');
        $query->execute([$jobId]);
        return $query->fetch(PDO::FETCH_ASSOC) ?: null;
    }

    // One predicate for both normal and direct worker leases. A failed/
    // cancelled prerequisite never permits the second task.
    private function infinityTaskMayLease(string $jobId, string $worker): bool {
        $task = $this->infinityTask($jobId);
        if ($task === null) return true;
        if ($task['target_worker'] !== $worker || (int)$task['paused'] === 1) return false;
        $query = $this->pdo->prepare("SELECT 1 FROM vc_access WHERE worker=? AND access='individual'");
        $query->execute([$worker]);
        if (!$query->fetchColumn()) return false;
        if ((int)$task['step'] === 1) return true;
        $query = $this->pdo->prepare('SELECT j.state FROM infinity_plan_tasks t JOIN jobs j ON j.id=t.job_id WHERE t.plan_id=? AND t.step=1');
        $query->execute([$task['plan_id']]);
        return $query->fetchColumn() === JOB_SUCCEEDED;
    }

    private function validateInfinityTaskResult(string $jobId, mixed $result): void {
        $task = $this->infinityTask($jobId);
        if ($task === null) return;
        $encoded = json_encode($result, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if (!is_array($result) || !is_string($encoded) || strlen($encoded)>65536 || ($result['status'] ?? null)!=='OK') {
            throw new JobTransitionException('Missing bounded audit evidence');
        }
        if ((int)$task['step'] === 1) {
            if (($result['install_performed'] ?? null)!==false || ($result['scan_truncated'] ?? null)!==false
                || !is_array($result['project_stacks'] ?? null) || !is_array($result['tools'] ?? null)
                || count($result['tools']) < 1 || count($result['tools']) > 100) {
                throw new JobTransitionException('Invalid Tool Forge evidence');
            }
        } elseif (($result['profile'] ?? null)!=='python-syntax' || ($result['sandbox'] ?? null)!=='bubblewrap'
            || ($result['isolation_preflight'] ?? null)!=='PASS' || ($result['exit_code'] ?? null)!==0
            || !is_int($result['source_files'] ?? null) || $result['source_files'] < 1) {
            throw new JobTransitionException('Invalid isolated syntax evidence');
        }
    }

    public function infinityPlan(string $id): ?array {
        $query = $this->pdo->prepare('SELECT * FROM infinity_plans WHERE id=?');
        $query->execute([$id]);
        $plan = $query->fetch(PDO::FETCH_ASSOC);
        if (!$plan) return null;
        $query = $this->pdo->prepare('SELECT t.step,j.id,j.state,j.result_hash,j.attempts FROM infinity_plan_tasks t JOIN jobs j ON j.id=t.job_id WHERE t.plan_id=? ORDER BY t.step');
        $query->execute([$id]);
        $tasks = []; $previous = null;
        foreach ($query->fetchAll(PDO::FETCH_ASSOC) as $row) {
            $step = (int)$row['step'];
            $state = $row['state'];
            $projected = $state;
            if ($step === 2 && $state === JOB_QUEUED && $previous !== JOB_SUCCEEDED) {
                $projected = in_array($previous,[JOB_FAILED,JOB_CANCELLED],true) ? 'BLOCKED' : 'WAITING_DEPENDENCY';
            }
            $tasks[]=['step'=>$step,'job_id'=>$row['id'],'role'=>$step===1?'Tool Hunter':'Quality Supervisor',
                'depends_on'=>$step===1?[]:[1],'state'=>$projected,'job_state'=>$state,'attempts'=>(int)$row['attempts'],
                'result_hash'=>$row['result_hash']];
            $previous=$state;
        }
        return ['id'=>$id,'project'=>$plan['project'],'target_worker'=>$plan['target_worker'],'mode'=>'fixed_local_audit',
            'paused'=>(bool)$plan['paused'],'revision'=>(int)$plan['revision'],'created_at'=>(int)$plan['created_at'],
            'global_intake_paused'=>vc_infinity_policy($this->pdo)['paused'],'running_jobs_stopped'=>false,
            'tasks'=>$tasks,'all_tasks_succeeded'=>count($tasks)===2 && count(array_filter($tasks,static fn(array $t):bool=>$t['state']===JOB_SUCCEEDED))===2,
            'release_ready'=>false];
    }

    public function infinityPlans(): array {
        $ids=$this->pdo->query('SELECT id FROM infinity_plans ORDER BY created_at DESC,id DESC LIMIT 50')->fetchAll(PDO::FETCH_COLUMN);
        return array_map(fn(string $id):array=>$this->infinityPlan($id),$ids);
    }

    public function setInfinityPlanPaused(string $id, bool $paused, int $expectedRevision): array {
        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            $plan=$this->infinityPlan($id);
            if ($plan===null || $plan['revision']!==$expectedRevision) throw new JobTransitionException('Plan absent or revision changed');
            if ($plan['paused']!==$paused) {
                $this->pdo->prepare('UPDATE infinity_plans SET paused=?,revision=revision+1 WHERE id=?')->execute([(int)$paused,$id]);
            }
            $this->pdo->exec('COMMIT');
        } catch (Throwable $e) { $this->pdo->exec('ROLLBACK'); throw $e; }
        return $this->infinityPlan($id);
    }

    /**
     * Jobs a user may see: admins see all, others only their own.
     * Jobs without an owner are visible to admins only.
     */
    public function listVisible(?int $userId, bool $isAdmin, int $limit = 100): array {
        // Dashboard and job lists never need potentially large worker results or payloads.
        $sql = 'SELECT id, state, attempts, max_attempts, progress, updated_at, kind, dead_lettered_at
                FROM jobs' . ($isAdmin ? '' : ' WHERE owner_user_id = ?')
             . ' ORDER BY updated_at DESC, id DESC LIMIT ?';
        $stmt = $this->pdo->prepare($sql);
        $stmt->execute($isAdmin ? [$limit] : [$userId, $limit]);
        return $stmt->fetchAll(PDO::FETCH_ASSOC);
    }

    /** Count the whole visible queue when a dashboard page may be truncated. */
    public function visibleStateCounts(?int $userId, bool $isAdmin): array {
        $sql = 'SELECT state, COUNT(*) FROM jobs'
             . ($isAdmin ? '' : ' WHERE owner_user_id = ?') . ' GROUP BY state';
        $stmt = $this->pdo->prepare($sql);
        $stmt->execute($isAdmin ? [] : [$userId]);
        return $stmt->fetchAll(PDO::FETCH_KEY_PAIR);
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
            $seen = $this->pdo->prepare('SELECT job_id,worker_id,type FROM job_events WHERE event_id = ?');
            $seen->execute([$eventId]);
            $job = $this->get($jobId);
            if ($job === null) {
                throw new JobTransitionException("Unknown job '$jobId'");
            }
            $previous = $seen->fetch(PDO::FETCH_ASSOC);
            if ($previous !== false) {
                if ($previous['job_id'] !== $jobId || ($previous['worker_id'] ?? '') !== $workerId || $previous['type'] !== $type)
                    throw new JobTransitionException('Event identity mismatch');
                $this->pdo->commit();
                return $job;
            }
            // A repeated result with a different event id is still the same result.
            // This is checked before the lease, because a finished job no longer
            // holds a lease and a lost response must not turn success into a 409.
            $resultHash = null;
            if ($type === JOB_EVENT_FINISHED && ($data['ok'] ?? false) === true) {
                $this->validateInfinityTaskResult($jobId, $data['result'] ?? null);
                $resultHash = $this->resultHash($data['result'] ?? null);
                if ($resultHash !== null && $job['result_hash'] === $resultHash
                    && in_array($job['state'], [JOB_SUCCEEDED, JOB_FAILED], true)) {
                    $finished = $this->pdo->prepare('SELECT worker_id FROM job_events WHERE job_id = ? AND type = ? AND to_state = ? ORDER BY rowid DESC LIMIT 1');
                    $finished->execute([$jobId, JOB_EVENT_FINISHED, JOB_SUCCEEDED]);
                    if ($finished->fetchColumn() !== $workerId) throw new JobTransitionException('Result replay from non-owner');
                    $this->pdo->commit();
                    return $job;
                }
            }

            if ($type !== JOB_EVENT_EXPIRE && $job['state'] !== JOB_QUEUED && $job['worker_id'] !== $workerId) {
                throw new JobTransitionException('Event from a worker that does not hold the lease');
            }

            $from = (string)$job['state'];
            if ($type === JOB_EVENT_EXPIRE) {
                if ($job['lease_expires_at'] === null || (int)$job['lease_expires_at'] >= $now)
                    throw new JobTransitionException('Lease has not expired');
            } elseif ($type === JOB_EVENT_LEASE) {
                $seconds = $data['lease_seconds'] ?? 60;
                if (!is_int($seconds) || $seconds < 5 || $seconds > 3600) throw new JobTransitionException('Invalid lease duration');
            } elseif ($from !== JOB_QUEUED && ($job['lease_expires_at'] === null || (int)$job['lease_expires_at'] < $now)) {
                throw new JobTransitionException('Lease has expired');
            }
            if ($type === JOB_EVENT_LEASE && vc_infinity_kind($job['kind']) && vc_infinity_policy($this->pdo)['paused']) {
                throw new JobTransitionException('Infinity intake paused');
            }
            if ($type === JOB_EVENT_LEASE && !$this->infinityTaskMayLease($jobId,$workerId)) {
                throw new JobTransitionException('Plan dependency, target worker or pause prevents lease');
            }
            if ($type === JOB_EVENT_LEASE && $this->workerPaused($workerId)) {
                throw new JobTransitionException('Worker-Auftragsannahme pausiert.');
            }
            if ($type === JOB_EVENT_LEASE && $job['kind'] === 'file_analysis' &&
                ($this->fileAnalysisAtCapacity() || $this->workerUnderPressure($workerId, $now))) {
                throw new JobTransitionException('Dateianalyse: freigegebenes Parallelitätslimit erreicht.');
            }
            $credit = self::isCreditJob($job);
            if ($credit && $type === JOB_EVENT_LEASE &&
                ((int)$job['attempts'] !== 0 || (int)$job['max_attempts'] !== 1)) {
                throw new JobTransitionException('Astra credit job has no permitted lease');
            }
            $to = job_next_state($from, $type, $data + [
                'attempts_left' => $credit ? 0 : (int)$job['max_attempts'] - (int)$job['attempts'],
            ]);

            // Started/progress events preserve the original lease. Otherwise a
            // normal start erases the expiry and neither completion nor recovery
            // can distinguish a live worker from an abandoned job.
            $leaseUntil = $job['lease_expires_at'];
            $workerOut = $job['worker_id'];
            $attempts = (int)$job['attempts'];
            $progress = (float)$job['progress'];
            $result = $job['result'];
            $storedHash = $job['result_hash'];
            $errorClass = $job['error_class'];
            $errorMessage = $job['error_message'];
            $deadLettered = $job['dead_lettered_at'];

            if ($type === JOB_EVENT_LEASE) {
                $attempts++;
                $workerOut = $workerId;
                $leaseUntil = $now + (int)($data['lease_seconds'] ?? 60);
                $progress = 0.0;
            } elseif ($type === JOB_EVENT_PROGRESS) {
                $progress = max(0.0, min(1.0, (float)($data['progress'] ?? $progress)));
            } elseif ($to === JOB_QUEUED) {
                $workerOut = null;
                $leaseUntil = null;
                $progress = 0.0;
            } elseif ($to === JOB_SUCCEEDED || $to === JOB_FAILED || $to === JOB_CANCELLED) {
                $workerOut = null;
                $leaseUntil = null;
            }

            if ($type === JOB_EVENT_FINISHED) {
                if ($to === JOB_SUCCEEDED) {
                    $result = $resultHash === null ? null : json_encode($data['result'], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
                    $storedHash = $resultHash;
                    $progress = 1.0;
                    $errorClass = null;
                    $errorMessage = null;
                } else {
                    $errorClass = (string)($data['error_class'] ?? JOB_ERROR_FATAL);
                    $errorMessage = (string)($data['error_message'] ?? '');
                }
                if ($to === JOB_QUEUED) {
                    // Transient failure: the attempt is spent, the work is not lost.
                    $progress = 0.0;
                }
                if ($to === JOB_FAILED) {
                    $deadLettered = $now;
                }
            }

            $upd = $this->pdo->prepare(
                'UPDATE jobs SET state = ?, attempts = ?, worker_id = ?, lease_expires_at = ?, progress = ?,
                 result = ?, result_hash = ?, error_class = ?, error_message = ?, dead_lettered_at = ?, updated_at = ?
                 WHERE id = ?'
            );
            $upd->execute([$to, $attempts, $workerOut, $leaseUntil, $progress,
                $result, $storedHash, $errorClass, $errorMessage, $deadLettered, $now, $jobId]);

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

    /** Canonical hash of a result, so a retried delivery is recognised. */
    private function resultHash(mixed $result): ?string {
        if ($result === null) {
            return null;
        }
        $encoded = json_encode($result, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        return $encoded === false ? null : hash('sha256', $encoded);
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
                if ($this->infinityTask($jobId)!==null) throw new JobTransitionException('Plan jobs cannot be restarted');
                if (self::isCreditJob($job)) {
                    throw new JobTransitionException('Astra credit jobs cannot be restarted; reconcile usage and create a new job explicitly');
                }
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

    /**
     * Hand the oldest queued job of a supported kind to a worker and lease it.
     * Runs as one immediate transaction, so two workers polling at the same
     * moment can never receive the same job.
     *
     * @param string[] $kinds job kinds the calling worker can actually execute
     */
    public function claimNext(string $workerId, array $kinds, int $now, int $leaseSeconds = 60): ?array {
        if ($leaseSeconds < 5 || $leaseSeconds > 3600) {
            throw new JobTransitionException('Lease length must be between 5 and 3600 seconds');
        }
        $wanted = [];
        foreach ($kinds as $kind) {
            if (is_string($kind) && job_kind_valid($kind)) {
                $wanted[$kind] = true;
            }
        }
        if ($wanted === []) {
            return null;
        }
        $wanted = array_keys($wanted);
        // Recover abandoned work before selecting a fresh lease. An expiry
        // candidate is revalidated transactionally, including concurrent renewal.
        $this->expireLeases($now);

        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            if ($this->workerPaused($workerId)) {
                $this->pdo->exec('COMMIT');
                return null;
            }
            if (vc_infinity_policy($this->pdo)['paused']) {
                $wanted = array_values(array_filter($wanted, static fn(string $kind): bool => !vc_infinity_kind($kind)));
            }
            if ($this->fileAnalysisAtCapacity() || $this->workerUnderPressure($workerId, $now)) {
                $wanted = array_values(array_filter($wanted, static fn(string $kind): bool => $kind !== 'file_analysis'));
            }
            if ($wanted === []) {
                $this->pdo->exec('COMMIT');
                return null;
            }
            $placeholders = implode(',', array_fill(0, count($wanted), '?'));
            $planFilter = $this->pdo->query('SELECT 1 FROM infinity_plans LIMIT 1')->fetchColumn() ? true : false;
            $query = $this->pdo->prepare(
                "SELECT id, attempts FROM jobs WHERE state = ? AND kind IN ($placeholders)
                 AND (kind != 'llm_inference' OR
                      COALESCE(json_extract(payload, '$.model'), '') != 'gpt-6.3-astra' OR
                      (attempts = 0 AND max_attempts = 1 AND NOT EXISTS (
                          SELECT 1 FROM job_events WHERE job_id = jobs.id AND type = 'lease'
                      )))
                 " . ($planFilter ? "AND NOT EXISTS (
                     SELECT 1 FROM infinity_plan_tasks t JOIN infinity_plans p ON p.id=t.plan_id
                     WHERE t.job_id=jobs.id AND (p.paused=1 OR p.target_worker!=? OR NOT EXISTS (
                         SELECT 1 FROM vc_access a WHERE a.worker=p.target_worker AND a.access='individual'
                     ) OR (t.step=2 AND NOT EXISTS (
                         SELECT 1 FROM infinity_plan_tasks prior JOIN jobs before_job ON before_job.id=prior.job_id
                         WHERE prior.plan_id=t.plan_id AND prior.step=1 AND before_job.state='SUCCEEDED'
                     )))
                 )" : "") . " ORDER BY updated_at ASC, rowid ASC LIMIT 1"
            );
            $query->execute(array_merge([JOB_QUEUED], $wanted, $planFilter ? [$workerId] : []));
            $candidate = $query->fetch();
            $query->closeCursor();
            if ($candidate === false) {
                $this->pdo->exec('COMMIT');
                return null;
            }
            $jobId = (string)$candidate['id'];
            $update = $this->pdo->prepare(
                'UPDATE jobs SET state = ?, attempts = ?, worker_id = ?, lease_expires_at = ?, progress = 0, updated_at = ?
                 WHERE id = ? AND state = ?'
            );
            $update->execute([JOB_LEASED, (int)$candidate['attempts'] + 1, $workerId, $now + $leaseSeconds, $now, $jobId, JOB_QUEUED]);
            if ($update->rowCount() !== 1) {
                $this->pdo->exec('ROLLBACK');
                return null;
            }
            $event = $this->pdo->prepare(
                'INSERT INTO job_events (event_id, job_id, type, from_state, to_state, worker_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)'
            );
            $event->execute([bin2hex(random_bytes(16)), $jobId, JOB_EVENT_LEASE, JOB_QUEUED, JOB_LEASED, $workerId, $now]);
            $this->pdo->exec('COMMIT');
            return $this->get($jobId);
        } catch (Throwable $e) {
            $this->pdo->exec('ROLLBACK');
            throw $e;
        }
    }

    /**
     * Store a checkpoint for a job this worker holds the lease on. Sequence
     * numbers must strictly increase, so an older attempt cannot overwrite the
     * progress of a newer one.
     */
    public function saveCheckpoint(string $jobId, string $workerId, int $seq, array $data, int $now): array {
        $this->pdo->beginTransaction();
        try {
            $job = $this->get($jobId);
            if ($job === null) {
                throw new JobTransitionException("Unknown job '$jobId'");
            }
            if (!in_array($job['state'], [JOB_LEASED, JOB_RUNNING, JOB_CANCEL_REQUESTED], true)) {
                throw new JobTransitionException("No active lease in state '{$job['state']}'");
            }
            if ((string)$job['worker_id'] !== $workerId) {
                throw new JobTransitionException('Checkpoint from a worker that does not hold the lease');
            }
            if ((int)$job['lease_expires_at'] < $now) {
                throw new JobTransitionException('Lease already expired');
            }
            if ($seq <= (int)$job['checkpoint_seq']) {
                throw new JobTransitionException('Checkpoint sequence must increase');
            }
            $encoded = json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            if ($encoded === false || strlen($encoded) > 16384) {
                throw new JobTransitionException('Checkpoint payload must be JSON under 16 KiB');
            }
            $this->pdo->prepare('INSERT INTO job_checkpoints (job_id, seq, data, worker_id, created_at) VALUES (?, ?, ?, ?, ?)')
                ->execute([$jobId, $seq, $encoded, $workerId, $now]);
            $this->pdo->prepare('UPDATE jobs SET checkpoint_seq = ?, updated_at = ? WHERE id = ?')
                ->execute([$seq, $now, $jobId]);
            $this->pdo->commit();
            return $this->get($jobId);
        } catch (Throwable $e) {
            $this->pdo->rollBack();
            throw $e;
        }
    }

    /** @return array<int, array{seq:int, data:string, worker_id:?string, created_at:int}> */
    public function checkpoints(string $jobId, int $limit = 20): array {
        $stmt = $this->pdo->prepare('SELECT seq, data, worker_id, created_at FROM job_checkpoints WHERE job_id = ? ORDER BY seq ASC LIMIT ?');
        $stmt->execute([$jobId, max(1, $limit)]);
        return $stmt->fetchAll();
    }

    /** Latest checkpoint for worker resume; history remains chronological. */
    public function latestCheckpoint(string $jobId): ?array {
        $stmt = $this->pdo->prepare('SELECT seq, data, worker_id, created_at FROM job_checkpoints WHERE job_id = ? ORDER BY seq DESC LIMIT 1');
        $stmt->execute([$jobId]);
        return $stmt->fetch() ?: null;
    }

    /** Failed jobs that used up every attempt and wait for a human decision. */
    public function deadLetters(int $limit = 100): array {
        $stmt = $this->pdo->prepare(
            'SELECT * FROM jobs WHERE state = ? AND dead_lettered_at IS NOT NULL ORDER BY dead_lettered_at DESC LIMIT ?'
        );
        $stmt->execute([JOB_FAILED, max(1, $limit)]);
        return $stmt->fetchAll();
    }

    /**
     * Move a dead-lettered job back to the queue with a full attempt budget.
     * Checkpoints are kept, so a worker can resume instead of restarting.
     */
    public function requeue(string $jobId, int $now): array {
        $this->pdo->beginTransaction();
        try {
            $job = $this->get($jobId);
            if ($job === null) {
                throw new JobTransitionException("Unknown job '$jobId'");
            }
            if (self::isCreditJob($job)) {
                throw new JobTransitionException('Astra credit jobs cannot be requeued; reconcile usage and create a new job explicitly');
            }
            if (vc_infinity_kind($job['kind'])) throw new JobTransitionException('Infinity jobs require a new explicit submission');
            if ($job['state'] !== JOB_FAILED || $job['dead_lettered_at'] === null) {
                throw new JobTransitionException("Only dead-lettered jobs can be requeued, not state '{$job['state']}'");
            }
            $this->pdo->prepare(
                'UPDATE jobs SET state = ?, attempts = 0, worker_id = NULL, lease_expires_at = NULL, progress = 0,
                 result = NULL, result_hash = NULL, error_class = NULL, error_message = NULL, dead_lettered_at = NULL,
                 updated_at = ? WHERE id = ?'
            )->execute([JOB_QUEUED, $now, $jobId]);
            $this->pdo->prepare(
                'INSERT INTO job_events (event_id, job_id, type, from_state, to_state, worker_id, created_at) VALUES (?, ?, ?, ?, ?, NULL, ?)'
            )->execute([bin2hex(random_bytes(16)), $jobId, JOB_EVENT_REQUEUE, JOB_FAILED, JOB_QUEUED, $now]);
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
            'SELECT id FROM jobs WHERE state IN (?, ?, ?) AND lease_expires_at IS NOT NULL AND lease_expires_at < ? ORDER BY lease_expires_at ASC LIMIT 100'
        );
        $stmt->execute([JOB_LEASED, JOB_RUNNING, JOB_CANCEL_REQUESTED, $now]);
        $ids = $stmt->fetchAll(PDO::FETCH_COLUMN);
        $changed = 0;
        foreach ($ids as $id) {
            try {
                $this->applyWorkerEvent(bin2hex(random_bytes(16)), (string)$id, JOB_EVENT_EXPIRE, '', $now);
                $changed++;
            } catch (JobTransitionException $error) {
                // A concurrent worker may already have completed or renewed it.
                $current = $this->get((string)$id);
                if ($current !== null && $current['lease_expires_at'] !== null && (int)$current['lease_expires_at'] < $now) throw $error;
            }
        }
        return $changed;
    }
}
