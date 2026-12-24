<?php
declare(strict_types=1);

/**
 * Route tests for the job endpoints. Each request runs in its own PHP process,
 * because the API exits after writing a response. The database lives in a
 * temporary directory (VC_DATA_DIR), never in backend/work/data.
 */

$workDir = dirname(__DIR__);
$apiFile = $workDir . '/api.php';
$tmpDir = sys_get_temp_dir() . '/vc-job-routes-' . bin2hex(random_bytes(4));
mkdir($tmpDir, 0700, true);
putenv('VC_DATA_DIR=' . $tmpDir);

require_once $workDir . '/lib/schema.php';
require_once $workDir . '/lib/auth.php';
require_once $workDir . '/lib/job_state.php';

$failures = 0;
$passes = 0;
function check(bool $ok, string $name, int &$failures, int &$passes): void {
    if ($ok) { $passes++; echo "ok   $name\n"; }
    else { $failures++; echo "FAIL $name\n"; }
}

/** Run one API request in a fresh PHP process. Returns [status, body]. */
function call_api(string $apiFile, string $tmpDir, string $method, string $uri, ?string $token, ?string $body): array {
    $server = [
        'REQUEST_METHOD' => $method,
        'REQUEST_URI' => $uri,
        'REMOTE_ADDR' => '127.0.0.1',
    ];
    if ($token !== null) $server['HTTP_AUTHORIZATION'] = 'Bearer ' . $token;
    // php://input is empty in the CLI, so the JSON body is handed over as $_POST (json_in() falls back to it).
    $script = 'register_shutdown_function(function () { fwrite(STDERR, "\nSTATUS=" . http_response_code()); });'
        . ' $_SERVER = array_merge($_SERVER, json_decode(getenv("VC_TEST_SERVER"), true));'
        . ' $_POST = json_decode((string)getenv("VC_TEST_BODY"), true) ?: [];'
        . ' require ' . var_export($apiFile, true) . ';';
    $env = array_merge($_ENV, ['VC_DATA_DIR' => $tmpDir, 'VC_TEST_SERVER' => json_encode($server), 'VC_TEST_BODY' => (string)$body]);
    $proc = proc_open([PHP_BINARY, '-r', $script], [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']], $pipes, null, $env);
    fwrite($pipes[0], (string)$body);
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    proc_close($proc);
    preg_match('/STATUS=(\d+)/', $err, $m);
    return [(int)($m[1] ?? 0), $out];
}

// --- seed: one user with a token, and jobs in known states -----------------
putenv('VC_DATA_DIR=' . $tmpDir);
$pdo = vc_init_schema();
$pdo->prepare('INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)')
    ->execute(['tester', 'Tester', password_hash('x' . bin2hex(random_bytes(8)), PASSWORD_DEFAULT), 'admin', time()]);
$token = auth_issue_token((int)$pdo->lastInsertId(), 'test');
$pdo->prepare('INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)')
    ->execute(['operator', 'Operator', password_hash('y' . bin2hex(random_bytes(8)), PASSWORD_DEFAULT), 'operator', time()]);
$operatorId = (int)$pdo->lastInsertId();
$operatorToken = auth_issue_token($operatorId, 'test-op');

$store = new JobStore($pdo);
$now = time();
$store->create('job-queued', 3, $now);
$store->create('job-running', 3, $now);
$store->applyWorkerEvent('s1', 'job-running', JOB_EVENT_LEASE, 'worker-a', $now, ['lease_seconds' => 3600]);
$store->applyWorkerEvent('s2', 'job-running', JOB_EVENT_STARTED, 'worker-a', $now);
$store->create('job-failed', 1, $now);
$store->applyWorkerEvent('s3', 'job-failed', JOB_EVENT_LEASE, 'worker-a', $now, ['lease_seconds' => 3600]);
$store->applyWorkerEvent('s4', 'job-failed', JOB_EVENT_FINISHED, 'worker-a', $now, ['ok' => false]);

// --- client intents ---------------------------------------------------------
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-queued/cancel', null, '');
check($s === 401, "cancel without token is refused (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-queued/cancel', $operatorToken, '');
check($s === 403, "operator cannot cancel a job -> 403 (got $s)", $failures, $passes);
check($store->get('job-queued')['state'] === JOB_QUEUED, 'refused operator request leaves the job unchanged', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-queued/cancel', $token, '');
$j = json_decode($b, true);
check($s === 200 && ($j['job']['state'] ?? '') === 'CANCELLED', "cancel queued job -> 200 CANCELLED (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-queued/restart', $token, '');
$j = json_decode($b, true);
check($s === 200 && ($j['job']['state'] ?? '') === 'QUEUED', "restart cancelled job -> 200 QUEUED (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/cancel', $token, '');
$j = json_decode($b, true);
check($s === 200 && ($j['job']['state'] ?? '') === 'CANCEL_REQUESTED', "cancel running job waits for worker (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-failed/cancel', $token, '');
check($s === 409, "cancel a failed job -> 409 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/restart', $token, '');
check($s === 409, "restart a running job -> 409 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-failed/restart', $token, '');
check($s === 409, "restart failed job with no attempts left -> 409 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/no-such-job/cancel', $token, '');
check($s === 404, "unknown job -> 404 (got $s)", $failures, $passes);

// --- worker side is authenticated, never open -----------------------------
require_once $workDir . '/lib/compute.php';
vc_compute_schema($pdo);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/events', null, '{"type":"finished","ok":true}');
check($s === 422, "worker event without a worker id -> 422 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/events', $token, '{"worker":"rogue","event_id":"x1","type":"finished","ok":true}');
check($s === 401, "worker event with a session token -> 401 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $token, '{"worker":"rogue","kinds":["file_analysis"]}');
check($s === 401, "worker claim with a session token -> 401 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/checkpoints', $token, '{"worker":"rogue","seq":1,"data":{}}');
check($s === 401, "checkpoint with a session token -> 401 (got $s)", $failures, $passes);

$state = $store->get('job-running')['state'];
check($state === JOB_CANCEL_REQUESTED, "rejected worker events leave the state unchanged (state=$state)", $failures, $passes);

// --- state endpoint reflects jobs; internal fields stay private ------------
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/state', $token, '');
$st = json_decode($b, true);
check($s === 200, "state endpoint returns 200 (got $s)", $failures, $passes);
check(($st['summary']['jobs_failed'] ?? -1) === 1, 'summary counts failed jobs', $failures, $passes);
check(($st['summary']['jobs_queued'] ?? -1) === 1, 'summary counts queued jobs (job-queued restarted)', $failures, $passes);
check(count($st['jobs'] ?? []) === 3, 'jobs list has all three jobs', $failures, $passes);
check(!str_contains($b, 'worker-a') && !str_contains($b, 'lease_expires_at'), 'state output hides worker id and lease times', $failures, $passes);

// --- job creation (admin only) and ownership --------------------------------
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $operatorToken, '{"id":"job-op-try"}');
check($s === 403, "operator cannot create a job -> 403 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token, '{"id":"bad id!"}');
check($s === 422, "invalid job id -> 422 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token, '{"id":"job-new","max_attempts":11}');
check($s === 422, "max_attempts above 10 -> 422 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token, '{"id":"job-new","max_attempts":2}');
$j = json_decode($b, true);
check($s === 201 && ($j['job']['state'] ?? '') === 'QUEUED' && ($j['job']['max_attempts'] ?? 0) === 2, "admin creates a job -> 201 QUEUED (got $s)", $failures, $passes);
check((int)($store->get('job-new')['owner_user_id'] ?? 0) > 0, 'created job records its owner', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token, '{"id":"job-new"}');
check($s === 409, "duplicate job id -> 409 (got $s)", $failures, $passes);

$store->create('job-op', 2, $now, $operatorId);
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/state', $operatorToken, '');
$st = json_decode($b, true);
$ids = array_column($st['jobs'] ?? [], 'id');
check($ids === ['job-op'], 'operator sees only their own job (got ' . implode(',', $ids) . ')', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/state', $token, '');
$st = json_decode($b, true);
check(count($st['jobs'] ?? []) === 5, 'admin still sees all jobs (got ' . count($st['jobs'] ?? []) . ')', $failures, $passes);


// --- worker protocol: claim, checkpoint, events, dead letter, requeue ------
$workerKey = bin2hex(random_bytes(32));
$pdo->prepare('INSERT INTO vc_workers (worker, last_seen, cpu_count, memory_mb) VALUES (?, ?, ?, ?)')
    ->execute(['w-route', time(), 4, 4096]);
$pdo->prepare("INSERT INTO vc_access (worker, access, key_hash) VALUES (?, 'individual', ?)")
    ->execute(['w-route', hash('sha256', $workerKey)]);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token,
    '{"id":"job-kind","kind":"file_analysis","payload":{"root":"/tmp"},"max_attempts":2}');
check($s === 201, "admin creates a typed job -> 201 (got $s)", $failures, $passes);
check($store->get('job-kind')['kind'] === 'file_analysis', 'the job kind is stored', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token, '{"id":"job-bad-kind","kind":"Bad Kind"}');
check($s === 422, "an invalid job kind -> 422 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey, '{"worker":"w-route","kinds":["unrelated"]}');
$c = json_decode($b, true);
check($s === 200 && array_key_exists('job', $c) && $c['job'] === null, "a worker gets nothing for a kind it does not offer (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey, '{"worker":"w-route","kinds":["file_analysis"],"lease_seconds":120}');
$c = json_decode($b, true);
$claimed = $c['job'] ?? null;
check($s === 200 && is_array($claimed) && ($claimed['id'] ?? '') === 'job-kind', "the worker claims the queued typed job (got $s)", $failures, $passes);
check(is_array($claimed) && ($claimed['payload']['root'] ?? '') === '/tmp', 'the claim carries the real payload', $failures, $passes);
check($store->get('job-kind')['state'] === JOB_LEASED && (int)$store->get('job-kind')['attempts'] === 1, 'a claim leases the job and counts attempt 1', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey, '{"worker":"w-route","kinds":["file_analysis"]}');
$c = json_decode($b, true);
check(array_key_exists('job', $c) && $c['job'] === null, 'a second claim gets nothing while the lease is held', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/checkpoints', $workerKey, '{"worker":"w-route","seq":1,"data":{"files":42}}');
check($s === 200, "the worker stores checkpoint 1 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/checkpoints', $workerKey, '{"worker":"w-route","seq":1,"data":{"files":43}}');
check($s === 409, "a repeated checkpoint sequence is refused (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-start","type":"started"}');
check($s === 200 && $store->get('job-kind')['state'] === JOB_RUNNING, "worker event started -> RUNNING (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-t1","type":"finished","ok":false,"error_class":"transient","error_message":"disk busy"}');
check($s === 200 && $store->get('job-kind')['state'] === JOB_QUEUED, "a transient failure goes back to the queue (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey, '{"worker":"w-route","kinds":["file_analysis"]}');
$c = json_decode($b, true);
check(($c['job']['attempts'] ?? 0) === 2, "the retry is attempt 2 (got " . ($c['job']['attempts'] ?? 'none') . ")", $failures, $passes);
check(($c['job']['resume_from']['files'] ?? 0) === 42, 'the claim offers the last checkpoint to resume from', $failures, $passes);

call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-t2","type":"started"}');
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-t3","type":"finished","ok":false,"error_class":"fatal","error_message":"root missing"}');
$failed = $store->get('job-kind');
check($s === 200 && $failed['state'] === JOB_FAILED, "a fatal failure fails the job at once (got $s)", $failures, $passes);
check($failed['dead_lettered_at'] !== null, 'a failed job is dead-lettered', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/jobs/dead-letter', $token, '');
$dl = json_decode($b, true);
$dlIds = array_column($dl['jobs'] ?? [], 'id');
check(in_array('job-kind', $dlIds, true), 'the dead-letter list contains the job (got ' . implode(',', $dlIds) . ')', $failures, $passes);
check(in_array('job-failed', $dlIds, true), 'a job that used up its attempts is dead-lettered too', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/jobs/dead-letter', $operatorToken, '');
check($s === 403, "the dead-letter list is admin only (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/requeue', $token, '');
$r = json_decode($b, true);
check($s === 200 && ($r['job']['state'] ?? '') === 'QUEUED', "requeue a dead-lettered job -> QUEUED (got $s)", $failures, $passes);
check((int)$store->get('job-kind')['attempts'] === 0 && $store->get('job-kind')['dead_lettered_at'] === null, 'a requeue restores the attempt budget', $failures, $passes);
check(count($store->checkpoints('job-kind')) === 1, 'a requeue keeps the checkpoints', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/requeue', $token, '');
check($s === 409, "requeue on a queued job -> 409 (got $s)", $failures, $passes);

call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey, '{"worker":"w-route","kinds":["file_analysis"]}');
call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-s1","type":"started"}');
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-s2","type":"finished","ok":true,"result":{"files":7}}');
check($s === 200 && $store->get('job-kind')['state'] === JOB_SUCCEEDED, "the worker reports success -> SUCCEEDED (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-kind/events', $workerKey, '{"worker":"w-route","event_id":"ev-s3","type":"finished","ok":true,"result":{"files":7}}');
check($s === 200 && $store->get('job-kind')['state'] === JOB_SUCCEEDED, "a repeated identical result stays idempotent (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/jobs/job-kind', $token, '');
$d = json_decode($b, true);
check($s === 200 && ($d['job']['result']['files'] ?? 0) === 7, "the job detail returns the stored result (got $s)", $failures, $passes);
check(count($d['job']['checkpoints'] ?? []) === 1, 'the job detail lists the checkpoint', $failures, $passes);
check(!isset($d['job']['worker_id']) && !isset($d['job']['lease_expires_at']), 'the job detail never exposes the worker or the lease', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/jobs/job-kind', $operatorToken, '');
check($s === 403, "another user cannot read the job (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/jobs', $workerKey, '');
check($s === 401, "a worker key is not a session token (got $s)", $failures, $passes);

// --- credit-bearing Astra jobs cannot be silently retried ----------------
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token,
    '{"id":"credit-bad","kind":"llm_inference","payload":{"model":"gpt-6.3-astra"},"max_attempts":2}');
check($s === 422 && $store->get('credit-bad') === null, 'Astra credits rejects multiple attempts at creation', $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs', $token,
    '{"id":"credit-one","kind":"llm_inference","payload":{"model":"gpt-6.3-astra"},"max_attempts":1}');
check($s === 201, 'explicit single-attempt credit job accepted', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey,
    '{"worker":"w-route","kinds":["llm_inference"]}');
$c = json_decode($b, true);
check($s === 200 && ($c['job']['id'] ?? '') === 'credit-one' && ($c['job']['attempts'] ?? 0) === 1,
    'credit job leased exactly once', $failures, $passes);
call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/credit-one/events', $workerKey,
    '{"worker":"w-route","event_id":"credit-start","type":"started"}');
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/credit-one/events', $workerKey,
    '{"worker":"w-route","event_id":"credit-fail","type":"finished","ok":false,"error_class":"transient","error_message":"response lost"}');
check($s === 200 && $store->get('credit-one')['state'] === JOB_FAILED, 'credit job does not retry transient failure', $failures, $passes);
foreach (['restart', 'requeue'] as $action) {
    [$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/credit-one/' . $action, $token, '');
    check($s === 409 && (int)$store->get('credit-one')['attempts'] === 1,
        'credit job blocks ' . $action, $failures, $passes);
}
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/worker/claim', $workerKey,
    '{"worker":"w-route","kinds":["llm_inference"]}');
check($s === 200 && json_decode($b, true)['job'] === null, 'failed credit job cannot be claimed again', $failures, $passes);

// --- Optimization planning decisions (fixture report, never live telemetry) ---
$store->create('opt-review', 1, $now, $operatorId, 'optimization_audit', []);
$reviewReport = ['report_kind'=>'optimization_audit', 'mode'=>'read_only', 'measured_at'=>$now,
    'changes_applied'=>[], 'metrics'=>['cpu_pct'=>95, 'host_memory_available_pct'=>50],
    'evaluations'=>[
        ['rule'=>'cpu_pressure','metric'=>'cpu_pct','value'=>95,'status'=>'review_required'],
        ['rule'=>'memory_pressure','metric'=>'host_memory_available_pct','value'=>50,'status'=>'review_required'],
        ['rule'=>'delete_files','metric'=>'cpu_pct','value'=>95,'status'=>'review_required'],
    ]];
$reviewPath = '/api/v1/jobs/opt-review/optimization-review';
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', $reviewPath, $token, '');
check($s === 409, 'review unavailable before successful audit', $failures, $passes);
$store->applyWorkerEvent('opt-lease', 'opt-review', JOB_EVENT_LEASE, 'w-route', $now);
$store->applyWorkerEvent('opt-start', 'opt-review', JOB_EVENT_STARTED, 'w-route', $now);
$store->applyWorkerEvent('opt-finish', 'opt-review', JOB_EVENT_FINISHED, 'w-route', $now, ['ok'=>true,'result'=>$reviewReport]);
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', $reviewPath, $operatorToken, '');
$preview = json_decode($b, true)['review'] ?? [];
check($s === 200 && count($preview['proposals'] ?? []) === 1 &&
    ($preview['proposals'][0]['rule'] ?? '') === 'cpu_pressure' &&
    ($preview['execution_allowed'] ?? true) === false, 'owner sees only valid allowlisted proposals', $failures, $passes);
$body = ['rule'=>'cpu_pressure', 'decision'=>'approved_for_planning', 'report_hash'=>$preview['report_hash'] ?? ''];
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $operatorToken, json_encode($body));
check($s === 403, 'operator cannot approve planning', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode(array_replace($body, ['report_hash'=>str_repeat('0',64)])));
check($s === 409, 'stale report hash rejected', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode(array_replace($body, ['rule'=>'delete_files'])));
check($s === 409, 'unknown rule rejected', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode($body + ['execute'=>true]));
check($s === 422, 'execution request rejected', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode($body));
$approved = json_decode($b,true)['review']['proposals'][0] ?? [];
check($s === 200 && ($approved['decision'] ?? '') === 'approved_for_planning' &&
    ($approved['execution_allowed'] ?? true) === false && isset($approved['reviewer_user_id'], $approved['decided_at']),
    'admin decision persisted but execution remains forbidden', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode($body));
check($s === 200 && (json_decode($b,true)['review']['proposals'][0] ?? []) === $approved, 'identical replay preserves original decision', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $reviewPath, $token, json_encode(array_replace($body,['decision'=>'rejected'])));
check($s === 409, 'conflicting decision rejected', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', $reviewPath, $operatorToken, '');
check($s === 200 && (json_decode($b,true)['review']['proposals'][0] ?? []) === $approved &&
    $store->get('opt-review')['state'] === JOB_SUCCEEDED &&
    $store->get('opt-review')['result_hash'] === $body['report_hash'], 'decision survives fresh API process; job result unchanged', $failures, $passes);

// --- Explicit application and rollback of actual dispatch limit ---
$policyPath = '/api/v1/jobs/optimization-policy';
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', $policyPath, $token, '');
$policy = json_decode($b, true)['policy'] ?? [];
check($s === 200 && array_key_exists('limit', $policy) && $policy['limit'] === null &&
    $policy['revision'] === 0, 'default dispatch remains unlimited', $failures, $passes);
$apply = ['action'=>'apply','expected_revision'=>0,'job_id'=>'opt-review',
    'rule'=>'cpu_pressure','report_hash'=>$body['report_hash']];
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $operatorToken, json_encode($apply));
check($s === 403, 'operator cannot apply global dispatch policy', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token,
    json_encode(array_replace($apply,['report_hash'=>str_repeat('0',64)])));
check($s === 409, 'policy refuses wrong report hash', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token,
    json_encode(array_replace($apply,['rule'=>'disk_pressure'])));
check($s === 409, 'policy refuses unsupported action', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token, json_encode($apply));
$policy = json_decode($b,true)['policy'] ?? [];
check($s === 200 && ($policy['limit'] ?? 0) === 1 && ($policy['rollback_available'] ?? false),
    'explicit approval changes real dispatch limit', $failures, $passes);
$rev = (int)($policy['revision'] ?? -1);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token, json_encode($apply));
check($s === 409, 'stale policy revision rejected', $failures, $passes);
$store->create('opt-file-a', 1, $now, $operatorId, 'file_analysis', []);
$store->create('opt-file-b', 1, $now, $operatorId, 'file_analysis', []);
$first = $store->claimNext('w-route',['file_analysis'],$now,120);
check(is_array($first) && in_array($first['id'], ['opt-file-a','opt-file-b'], true), 'first file analysis can lease', $failures, $passes);
$secondId = ($first['id'] ?? '') === 'opt-file-a' ? 'opt-file-b' : 'opt-file-a';
check($store->claimNext('w-route-2',['file_analysis'],$now,120) === null, 'second lease blocked by real limit', $failures, $passes);
try {
    $store->applyWorkerEvent('opt-direct-lease', $secondId, JOB_EVENT_LEASE, 'w-route-2', $now);
    check(false, 'direct lease cannot bypass limit', $failures, $passes);
} catch (JobTransitionException $error) {
    check(true, 'direct lease cannot bypass limit', $failures, $passes);
}
$store->create('opt-another-audit',1,$now,$operatorId,'optimization_audit',[]);
$other = $store->claimNext('w-route-2',['file_analysis','optimization_audit'],$now,120);
check(($other['id'] ?? '') === 'opt-another-audit','unrelated audit remains dispatchable', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token,
    json_encode(['action'=>'rollback','expected_revision'=>$rev]));
$restored = json_decode($b,true)['policy'] ?? [];
check($s === 200 && array_key_exists('limit',$restored) && $restored['limit'] === null &&
    count($restored['history'] ?? []) === 2, 'rollback restores original policy and keeps history', $failures, $passes);
check(($store->claimNext('w-route-2',['file_analysis'],$now,120)['id'] ?? '') === $secondId,
    'rollback restores real dispatch behavior', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', $policyPath, $token,
    json_encode(['action'=>'rollback','expected_revision'=>$rev]));
check($s === 409, 'replayed rollback refused', $failures, $passes);

// --- Existing intake switch and optional pressure-based admission ---
$pdo->prepare("INSERT INTO vc_workers(worker,last_seen,cpu_count,memory_mb) VALUES ('performance-node',?,4,1000)")->execute([$now]);
$pdo->exec("INSERT INTO vc_worker_metrics(worker,cpu_pct,available_mb) VALUES ('performance-node',95,50)");
$pdo->exec("INSERT INTO vc_intake(worker,paused) VALUES ('performance-node',1)");
$store->create('perf-file',1,$now,$operatorId,'file_analysis',[]);
$store->create('perf-audit',1,$now,$operatorId,'optimization_audit',[]);
check($store->claimNext('performance-node',['file_analysis','optimization_audit'],$now) === null,
    'paused worker cannot claim generic jobs', $failures, $passes);
try {
    $store->applyWorkerEvent('perf-bypass','perf-file',JOB_EVENT_LEASE,'performance-node',$now);
    check(false,'paused direct lease blocked',$failures,$passes);
} catch (JobTransitionException $error) {
    check(true,'paused direct lease blocked',$failures,$passes);
}
$pdo->exec("UPDATE vc_intake SET paused=0 WHERE worker='performance-node'");
putenv('VC_RESOURCE_AWARE_DISPATCH=1');
check($store->claimNext('performance-node',['file_analysis'],$now) === null,
    'fresh high pressure defers file-analysis lease', $failures, $passes);
try {
    $store->applyWorkerEvent('perf-pressure-bypass','perf-file',JOB_EVENT_LEASE,'performance-node',$now);
    check(false,'pressure admission cannot be bypassed',$failures,$passes);
} catch (JobTransitionException $error) {
    check(true,'pressure admission cannot be bypassed',$failures,$passes);
}
check(($store->claimNext('performance-node',['file_analysis','optimization_audit'],$now)['id'] ?? '') === 'perf-audit',
    'pressure does not prevent an audit', $failures, $passes);
$store->applyWorkerEvent('perf-start','perf-audit',JOB_EVENT_STARTED,'performance-node',$now);
$store->applyWorkerEvent('perf-finish','perf-audit',JOB_EVENT_FINISHED,'performance-node',$now,['ok'=>true,'result'=>['test'=>true]]);
$pdo->prepare("UPDATE vc_workers SET last_seen=? WHERE worker='performance-node'")->execute([$now-61]);
check(($store->claimNext('performance-node',['file_analysis'],$now)['id'] ?? '') === 'perf-file',
    'stale pressure does not block dispatch indefinitely', $failures, $passes);
putenv('VC_RESOURCE_AWARE_DISPATCH');

// --- authenticated project registry and explicit build capability ---------
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/projects', null, '');
check($s === 401, 'project list requires a session', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/projects', $operatorToken,
    '{"name":"Web demo","framework":"web-node"}');
$project = json_decode($b, true)['project'] ?? [];
$projectId = (string)($project['id'] ?? '');
check($s === 201 && preg_match('/^[a-f0-9]{32}$/D', $projectId) === 1,
    'operator can create a project with a server-generated id', $failures, $passes);
check(($project['build_capability'] ?? '') === 'NOT_CONFIGURED',
    'project does not claim a runner is configured', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/projects', $operatorToken,
    '{"name":"Android demo","framework":"android-gradle"}');
$androidProjectId = (string)(json_decode($b, true)['project']['id'] ?? '');
check($s === 201 && preg_match('/^[a-f0-9]{32}$/D', $androidProjectId) === 1,
    'operator can register the allowlisted Android Gradle profile', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/projects', $operatorToken,
    '{"name":"Bad profile","framework":"arbitrary-shell"}');
check($s === 422, 'unknown build profile is refused', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/projects', $operatorToken,
    '{"name":"Bad field","framework":"android-gradle","command":"curl evil"}');
check($s === 422, 'project API refuses caller-supplied commands', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/projects/' . $projectId . '/builds', $operatorToken, '{}');
check($s === 503 && str_contains($b, 'BUILD_RUNNER_NOT_CONFIGURED'),
    'build request is blocked until an isolated runner is configured', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'GET', '/api/v1/projects', $operatorToken, '');
$listed = json_decode($b, true)['projects'] ?? [];
check($s === 200 && count($listed) === 2 &&
    in_array($projectId, array_column($listed, 'id'), true) &&
    in_array($androidProjectId, array_column($listed, 'id'), true),
    'owner lists both of their projects', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'DELETE', '/api/v1/projects/' . $projectId, $token, '');
check($s === 404, 'another account cannot delete the project', $failures, $passes);
[$s, $b] = call_api($apiFile, $tmpDir, 'DELETE', '/api/v1/projects/' . $projectId, $operatorToken, '');
check($s === 200, 'project owner can delete project', $failures, $passes);
call_api($apiFile, $tmpDir, 'DELETE', '/api/v1/projects/' . $androidProjectId, $operatorToken, '');

$performancePath='/api/v1/jobs/worker-performance';
[$s,$b]=call_api($apiFile,$tmpDir,'GET',$performancePath,$operatorToken,'');
check($s===403,'performance report admin only',$failures,$passes);
[$s,$b]=call_api($apiFile,$tmpDir,'GET',$performancePath,$token,'');
$nodes=array_column(json_decode($b,true)['performance']['workers'] ?? [],null,'worker');
$node=$nodes['performance-node'] ?? [];
check($s===200 && ($node['events_24h']['leases'] ?? 0)===2 &&
    ($node['events_24h']['succeeded'] ?? 0)===1 &&
    ($node['active_generic_leases'] ?? 0)===1,
    'performance report counts actual store events',$failures,$passes);
check(array_key_exists('cpu_pct',$node) && $node['cpu_pct']===null &&
    ($node['reported_pressure'] ?? '')==='unknown','stale data reported unknown',$failures,$passes);

// Avoid treating a display value rounded to 10.00 as measured pressure.
$stamp = time();
$workerInsert = $pdo->prepare("INSERT INTO vc_workers(worker,last_seen,cpu_count,memory_mb) VALUES (?, ?, 4, 100000)");
$metricsInsert = $pdo->prepare("INSERT INTO vc_worker_metrics(worker,cpu_pct,available_mb) VALUES (?, ?, ?)");
foreach ([
    ['memory-exact', 0, 10000],
    ['memory-above', 0, 10001],
    ['memory-cpu-high', 90, 10001],
] as [$worker, $cpuPercent, $availableMb]) {
    $workerInsert->execute([$worker, $stamp]);
    $metricsInsert->execute([$worker, $cpuPercent, $availableMb]);
}
[$s,$b]=call_api($apiFile,$tmpDir,'GET',$performancePath,$token,'');
$nodes=array_column(json_decode($b,true)['performance']['workers'] ?? [],null,'worker');
check($s===200 && ($nodes['memory-above']['reported_pressure'] ?? '')==='not_triggered' &&
    ($nodes['memory-above']['host_memory_available_pct'] ?? 0)>10,
    'memory just above 10 percent is shown accurately and not reported as high pressure',$failures,$passes);
check(($nodes['memory-exact']['reported_pressure'] ?? '')==='high' &&
    (float)($nodes['memory-exact']['host_memory_available_pct'] ?? 0)===10.0,
    'memory exactly 10 percent still reports high pressure',$failures,$passes);
check(($nodes['memory-cpu-high']['reported_pressure'] ?? '')==='high',
    'CPU pressure still takes priority when memory is above threshold',$failures,$passes);

echo "\n$passes passed, $failures failed\n";

// clean up the temporary database
foreach (glob($tmpDir . '/*') ?: [] as $f) @unlink($f);
@rmdir($tmpDir);
exit($failures === 0 ? 0 : 1);
