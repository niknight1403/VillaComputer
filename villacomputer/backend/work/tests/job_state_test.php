<?php
declare(strict_types=1);

require __DIR__ . '/../lib/job_state.php';

$failures = 0;
$passes = 0;

function check(bool $ok, string $name, int &$failures, int &$passes): void {
    if ($ok) { $passes++; echo "ok   $name\n"; }
    else { $failures++; echo "FAIL $name\n"; }
}

function throws(callable $fn): bool {
    try { $fn(); return false; } catch (JobTransitionException $e) { return true; }
}

// --- pure transitions -----------------------------------------------------
check(job_next_state(JOB_QUEUED, JOB_EVENT_LEASE) === JOB_LEASED, 'queued -> leased', $failures, $passes);
check(job_next_state(JOB_LEASED, JOB_EVENT_STARTED) === JOB_RUNNING, 'leased -> running on start', $failures, $passes);
check(job_next_state(JOB_RUNNING, JOB_EVENT_FINISHED, ['ok' => true]) === JOB_SUCCEEDED, 'running -> succeeded', $failures, $passes);
check(job_next_state(JOB_RUNNING, JOB_EVENT_FINISHED, ['ok' => false]) === JOB_FAILED, 'running -> failed', $failures, $passes);
check(throws(fn() => job_next_state(JOB_QUEUED, JOB_EVENT_FINISHED, ['ok' => true])), 'queued cannot finish without a lease', $failures, $passes);
check(throws(fn() => job_next_state(JOB_SUCCEEDED, JOB_EVENT_LEASE)), 'succeeded is terminal', $failures, $passes);
check(job_next_state(JOB_CANCEL_REQUESTED, JOB_EVENT_CANCEL_ACK) === JOB_CANCELLED, 'cancel acknowledged -> cancelled', $failures, $passes);
check(job_next_state(JOB_CANCEL_REQUESTED, JOB_EVENT_FINISHED, ['ok' => true]) === JOB_SUCCEEDED, 'finish before cancel keeps real outcome', $failures, $passes);
check(throws(fn() => job_next_state(JOB_RUNNING, JOB_EVENT_CANCEL_ACK)), 'cancel ack without cancel request is rejected', $failures, $passes);
check(job_next_state(JOB_RUNNING, JOB_EVENT_EXPIRE, ['attempts_left' => 2]) === JOB_QUEUED, 'expired lease with attempts left -> queued', $failures, $passes);
check(job_next_state(JOB_RUNNING, JOB_EVENT_EXPIRE, ['attempts_left' => 0]) === JOB_FAILED, 'expired lease without attempts -> failed', $failures, $passes);
check(throws(fn() => job_next_state(JOB_QUEUED, JOB_EVENT_EXPIRE, ['attempts_left' => 1])), 'queued job has no lease to expire', $failures, $passes);

check(job_request_cancel(JOB_QUEUED) === JOB_CANCELLED, 'cancel queued job drops it at once', $failures, $passes);
check(job_request_cancel(JOB_RUNNING) === JOB_CANCEL_REQUESTED, 'cancel running job waits for worker', $failures, $passes);
check(throws(fn() => job_request_cancel(JOB_SUCCEEDED)), 'cannot cancel a succeeded job', $failures, $passes);
check(job_request_restart(JOB_FAILED, 1, 3) === JOB_QUEUED, 'restart failed job with attempts left', $failures, $passes);
check(throws(fn() => job_request_restart(JOB_FAILED, 3, 3)), 'restart refused when attempts are used up', $failures, $passes);
check(throws(fn() => job_request_restart(JOB_RUNNING, 1, 3)), 'cannot restart a running job', $failures, $passes);

// --- durable store on in-memory SQLite -------------------------------------
$pdo = new PDO('sqlite::memory:', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$pdo->exec('PRAGMA foreign_keys = ON');
$store = new JobStore($pdo);
$now = 1000;

$store->create('job-1', 2, $now);
check($store->get('job-1')['state'] === JOB_QUEUED, 'store: new job is queued', $failures, $passes);

$j = $store->applyWorkerEvent('e1', 'job-1', JOB_EVENT_LEASE, 'w1', $now, ['lease_seconds' => 30]);
check($j['state'] === JOB_LEASED && $j['worker_id'] === 'w1' && (int)$j['attempts'] === 1, 'store: lease sets worker and attempt 1', $failures, $passes);

$dup = $store->applyWorkerEvent('e1', 'job-1', JOB_EVENT_LEASE, 'w1', $now + 1);
check($dup['state'] === JOB_LEASED && (int)$dup['attempts'] === 1, 'store: duplicate event id is ignored', $failures, $passes);

check(throws(fn() => $store->applyWorkerEvent('e2', 'job-1', JOB_EVENT_STARTED, 'intruder', $now)), 'store: other worker cannot act on the lease', $failures, $passes);

$j = $store->applyWorkerEvent('e3', 'job-1', JOB_EVENT_STARTED, 'w1', $now + 1);
check($j['state'] === JOB_RUNNING, 'store: started -> running', $failures, $passes);

$j = $store->applyWorkerEvent('e4', 'job-1', JOB_EVENT_PROGRESS, 'w1', $now + 2, ['progress' => 0.5]);
check(abs((float)$j['progress'] - 0.5) < 1e-9, 'store: progress stored', $failures, $passes);

$j = $store->request('job-1', 'cancel', $now + 3);
check($j['state'] === JOB_CANCEL_REQUESTED, 'store: cancel request waits for worker', $failures, $passes);

$j = $store->applyWorkerEvent('e5', 'job-1', JOB_EVENT_CANCEL_ACK, 'w1', $now + 4);
check($j['state'] === JOB_CANCELLED && $j['worker_id'] === null, 'store: cancel ack ends job and frees worker', $failures, $passes);

$j = $store->request('job-1', 'restart', $now + 5);
check($j['state'] === JOB_QUEUED, 'store: restart queues job again', $failures, $passes);

$store->applyWorkerEvent('e6', 'job-1', JOB_EVENT_LEASE, 'w2', $now + 6, ['lease_seconds' => 10]);
check((int)$store->get('job-1')['attempts'] === 2, 'store: second lease is attempt 2', $failures, $passes);

check($store->expireLeases($now + 10) === 0, 'store: lease not yet expired (boundary)', $failures, $passes);
check($store->expireLeases($now + 20) === 1, 'store: silent worker lease expires', $failures, $passes);
check($store->get('job-1')['state'] === JOB_FAILED, 'store: expired lease with no attempts left -> failed', $failures, $passes);
check($store->get('job-1')['worker_id'] === null, 'store: expired job has no worker', $failures, $passes);
check(throws(fn() => $store->request('job-1', 'restart', $now + 21)), 'store: restart refused after max attempts', $failures, $passes);

$events = (int)$pdo->query("SELECT COUNT(*) FROM job_events WHERE job_id = 'job-1'")->fetchColumn();
check($events === 8, "store: every accepted transition has one event row (got $events)", $failures, $passes);

check(throws(fn() => $store->applyWorkerEvent('e9', 'missing', JOB_EVENT_LEASE, 'w1', $now)), 'store: unknown job rejected', $failures, $passes);

// --- heartbeat (sprint 5) ---------------------------------------------------
$store->create('hb', 3, 2000);
$store->applyWorkerEvent('h1', 'hb', JOB_EVENT_LEASE, 'w1', 2000, ['lease_seconds' => 30]);
$h = $store->heartbeat('hb', 'w1', 2010, 60);
check((int)$h['lease_expires_at'] === 2070, 'heartbeat extends the lease from now', $failures, $passes);
check($h['state'] === JOB_LEASED, 'heartbeat does not change the state', $failures, $passes);
check(throws(fn() => $store->heartbeat('hb', 'intruder', 2011, 60)), 'heartbeat from another worker is refused', $failures, $passes);
check(throws(fn() => $store->heartbeat('hb', 'w1', 2011, 1)), 'lease length below 5 seconds is refused', $failures, $passes);
check(throws(fn() => $store->heartbeat('hb', 'w1', 2011, 7200)), 'lease length above 3600 seconds is refused', $failures, $passes);
check(throws(fn() => $store->heartbeat('hb', 'w1', 2071, 60)), 'an expired lease cannot be revived by heartbeat', $failures, $passes);
$store->create('hb-queued', 3, 2000);
check(throws(fn() => $store->heartbeat('hb-queued', 'w1', 2001, 60)), 'heartbeat on a queued job is refused', $failures, $passes);
check(throws(fn() => $store->heartbeat('missing', 'w1', 2001, 60)), 'heartbeat on an unknown job is refused', $failures, $passes);

$legacy = new PDO('sqlite::memory:', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$legacy->exec('CREATE TABLE jobs (id TEXT PRIMARY KEY, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3, worker_id TEXT, lease_expires_at INTEGER, progress REAL NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL)');
$legacy->exec("INSERT INTO jobs (id, state, updated_at) VALUES ('old', 'QUEUED', 1)");
new JobStore($legacy);
$cols = array_column($legacy->query('PRAGMA table_info(jobs)')->fetchAll(), 'name');
check(in_array('owner_user_id', $cols, true), 'an older jobs table gets the owner column', $failures, $passes);

echo "\n$passes passed, $failures failed\n";
exit($failures === 0 ? 0 : 1);
