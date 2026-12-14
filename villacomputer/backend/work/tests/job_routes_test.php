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

// --- worker side is closed ------------------------------------------------
[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/events', null, '{"type":"finished","ok":true}');
check($s === 503, "worker events without auth -> 503 (got $s)", $failures, $passes);

[$s, $b] = call_api($apiFile, $tmpDir, 'POST', '/api/v1/jobs/job-running/events', $token, '{"type":"finished","ok":true}');
check($s === 503 && str_contains($b, 'NOT_CONFIGURED'), "worker events with a user token -> 503 NOT_CONFIGURED (got $s)", $failures, $passes);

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

echo "\n$passes passed, $failures failed\n";

// clean up the temporary database
foreach (glob($tmpDir . '/*') ?: [] as $f) @unlink($f);
@rmdir($tmpDir);
exit($failures === 0 ? 0 : 1);
