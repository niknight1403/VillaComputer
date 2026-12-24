<?php
declare(strict_types=1);

/**
 * HTTP surface of the generic job engine.
 *
 * Two trust domains meet here and are never mixed:
 *   - an enrolled worker authenticates with its own bearer key and may only
 *     touch the lease it holds (claim, event, checkpoint);
 *   - a user authenticates with a session token and may only read, create,
 *     cancel, restart or requeue, and only for jobs they own (admins: all).
 *
 * No route here reports work as done. Every terminal state comes from a worker
 * event that was authenticated against a live lease.
 */

require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/enrollment.php';
require_once __DIR__ . '/job_state.php';
require_once __DIR__ . '/optimization_reviews.php';
require_once __DIR__ . '/optimization_dispatch.php';
require_once __DIR__ . '/worker_performance.php';

const VC_WORKER_ID_PATTERN = '/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/D';
const VC_JOB_ID_PATTERN = '/^[A-Za-z0-9_-]{1,64}$/D';

/** What a worker needs to execute a job: payload plus the last checkpoint. */
function vc_job_worker_view(JobStore $store, array $job): array {
    $latest = $store->latestCheckpoint((string)$job['id']);
    return [
        'id' => (string)$job['id'],
        'kind' => (string)$job['kind'],
        'state' => (string)$job['state'],
        'attempts' => (int)$job['attempts'],
        'max_attempts' => (int)$job['max_attempts'],
        'lease_expires_at' => (int)($job['lease_expires_at'] ?? 0),
        'payload' => vc_job_json((string)($job['payload'] ?? '{}')),
        'checkpoint_seq' => (int)($job['checkpoint_seq'] ?? 0),
        'resume_from' => $latest === null ? null : vc_job_json((string)$latest['data']),
    ];
}

/** Detail view for a user: no worker identity, no lease secret, no lease window. */
function vc_job_detail(JobStore $store, array $job): array {
    $view = vc_job_public($job);
    $view['kind'] = (string)$job['kind'];
    $view['payload'] = vc_job_json((string)($job['payload'] ?? '{}'));
    $view['result'] = $job['result'] === null ? null : vc_job_json((string)$job['result']);
    $view['error_class'] = $job['error_class'] === null ? null : (string)$job['error_class'];
    $view['error_message'] = $job['error_message'] === null ? null : (string)$job['error_message'];
    $view['dead_lettered'] = $job['dead_lettered_at'] !== null;
    $view['dead_lettered_at'] = $job['dead_lettered_at'] === null ? null : (int)$job['dead_lettered_at'];
    $view['checkpoint_seq'] = (int)($job['checkpoint_seq'] ?? 0);
    $view['checkpoints'] = array_map(static fn(array $c): array => [
        'seq' => (int)$c['seq'],
        'created_at' => (int)$c['created_at'],
        'data' => vc_job_json((string)$c['data']),
    ], $store->checkpoints((string)$job['id'], 20));
    return $view;
}

function vc_job_json(string $raw): mixed {
    $decoded = json_decode($raw, true);
    return $decoded === null && $raw !== 'null' ? $raw : $decoded;
}

/** A user may read a job if they own it; admins may read everything. */
function vc_job_may_read(array $job, array $user): bool {
    if (($user['role'] ?? '') === 'admin') return true;
    return $job['owner_user_id'] !== null && (int)$job['owner_user_id'] === (int)$user['id'];
}

function vc_require_admin(array $user): void {
    if (($user['role'] ?? '') !== 'admin') {
        json_out(['ok' => false, 'error' => 'Nur Administratoren dürfen Jobs verwalten.'], 403);
    }
}

/** Authenticate the calling worker and return its id. */
function vc_require_worker(PDO $pdo, array $input): string {
    $worker = $input['worker'] ?? null;
    if (!is_string($worker) || !preg_match(VC_WORKER_ID_PATTERN, $worker)) {
        json_out(['ok' => false, 'error' => 'Ungültige Worker-ID.'], 422);
    }
    if (!vc_worker_authorized($pdo, $worker)) {
        json_out(['ok' => false, 'error' => 'Ungültiger Worker-Zugang.'], 401);
    }
    return $worker;
}

/**
 * Route /api/v1/jobs* and /api/v1/worker/*. Returns without output when the
 * path belongs to another router.
 */
function vc_jobs_api(PDO $pdo, string $path, string $method): void {
    if (!str_starts_with($path, '/api/v1/jobs') && $path !== '/api/v1/worker/claim') {
        return;
    }
    $store = new JobStore($pdo);
    // Generic routes share the same access, heartbeat and intake tables.
    vc_compute_schema($pdo);

    // ---- worker protocol -------------------------------------------------
    if ($path === '/api/v1/worker/claim') {
        if ($method !== 'POST') {
            json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
        }
        $input = json_in();
        $worker = vc_require_worker($pdo, $input);
        $kinds = $input['kinds'] ?? [];
        if (!is_array($kinds) || count($kinds) > 16) {
            json_out(['ok' => false, 'error' => 'kinds muss eine Liste sein (höchstens 16 Einträge).'], 422);
        }
        foreach ($kinds as $kind) {
            if (!is_string($kind) || !job_kind_valid($kind)) {
                json_out(['ok' => false, 'error' => 'Unbekannter Job-Typ.'], 422);
            }
        }
        $lease = $input['lease_seconds'] ?? 60;
        if (!is_int($lease) || $lease < 5 || $lease > 3600) {
            json_out(['ok' => false, 'error' => 'lease_seconds muss zwischen 5 und 3600 liegen.'], 422);
        }
        try {
            $job = $store->claimNext($worker, array_values($kinds), time(), $lease);
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => 'Zuweisung nicht möglich.'], 409);
        }
        json_out(['ok' => true, 'job' => $job === null ? null : vc_job_worker_view($store, $job)]);
    }

    if ($method === 'POST' && preg_match('#^/api/v1/jobs/([A-Za-z0-9_-]{1,64})/events$#', $path, $m)) {
        $input = json_in();
        $worker = vc_require_worker($pdo, $input);
        $eventId = $input['event_id'] ?? null;
        $type = $input['type'] ?? null;
        if (!is_string($eventId) || !preg_match('/^[A-Za-z0-9_.:-]{1,64}$/D', $eventId) || !is_string($type)) {
            json_out(['ok' => false, 'error' => 'event_id und type erforderlich.'], 422);
        }
        $allowed = [JOB_EVENT_LEASE, JOB_EVENT_STARTED, JOB_EVENT_PROGRESS, JOB_EVENT_FINISHED, JOB_EVENT_CANCEL_ACK];
        if (!in_array($type, $allowed, true)) {
            json_out(['ok' => false, 'error' => 'Unbekannter Ereignistyp.'], 422);
        }
        $data = ['lease_seconds' => $input['lease_seconds'] ?? 60, 'progress' => $input['progress'] ?? 0.0];
        if ($type === JOB_EVENT_FINISHED) {
            $ok = $input['ok'] ?? null;
            if (!is_bool($ok)) {
                json_out(['ok' => false, 'error' => 'finished benötigt ok (boolesch).'], 422);
            }
            $data['ok'] = $ok;
            if (!$ok) {
                $class = $input['error_class'] ?? JOB_ERROR_FATAL;
                if (!in_array($class, [JOB_ERROR_TRANSIENT, JOB_ERROR_FATAL], true)) {
                    json_out(['ok' => false, 'error' => 'error_class muss transient oder fatal sein.'], 422);
                }
                $data['error_class'] = $class;
                $message = $input['error_message'] ?? '';
                if (!is_string($message) || strlen($message) > 500) {
                    json_out(['ok' => false, 'error' => 'error_message zu lang.'], 422);
                }
                $data['error_message'] = $message;
            } else {
                $data['result'] = $input['result'] ?? null;
            }
        }
        if ($type === JOB_EVENT_PROGRESS && (!is_float($data['progress']) && !is_int($data['progress']))) {
            json_out(['ok' => false, 'error' => 'progress muss eine Zahl sein.'], 422);
        }
        try {
            $job = $store->applyWorkerEvent($eventId, $m[1], $type, $worker, time(), $data);
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => $error->getMessage()], 409);
        }
        json_out(['ok' => true, 'job' => vc_job_worker_view($store, $job)]);
    }

    if ($method === 'POST' && preg_match('#^/api/v1/jobs/([A-Za-z0-9_-]{1,64})/checkpoints$#', $path, $m)) {
        $input = json_in();
        $worker = vc_require_worker($pdo, $input);
        $seq = $input['seq'] ?? null;
        $data = $input['data'] ?? null;
        if (!is_int($seq) || $seq < 1 || $seq > 100000 || !is_array($data)) {
            json_out(['ok' => false, 'error' => 'seq (1–100000) und data (Objekt) erforderlich.'], 422);
        }
        try {
            $job = $store->saveCheckpoint($m[1], $worker, $seq, $data, time());
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => $error->getMessage()], 409);
        }
        json_out(['ok' => true, 'checkpoint_seq' => (int)$job['checkpoint_seq']]);
    }

    // ---- user surface ----------------------------------------------------
    $user = auth_require_user();

    if ($path === '/api/v1/jobs/infinity-plans') {
        vc_require_admin($user);
        if ($method==='GET') json_out(['ok'=>true,'plans'=>$store->infinityPlans()]);
        if ($method!=='POST') json_out(['ok'=>false,'error'=>'Methode nicht erlaubt.'],405);
        $input=json_in();
        if (array_diff(array_keys($input),['id','project','target_worker'])!==[]
            || !is_string($input['id'] ?? null) || !preg_match(VC_JOB_ID_PATTERN,$input['id'])
            || !vc_infinity_project($input['project'] ?? null) || !is_string($input['target_worker'] ?? null)
            || !preg_match(VC_WORKER_ID_PATTERN,$input['target_worker'])) {
            json_out(['ok'=>false,'error'=>'Plan-ID, lokales Projekt und einzeln registrierter Worker erforderlich.'],422);
        }
        try {
            $plan=$store->createInfinityPlan($input['id'],$input['project'],$input['target_worker'],(int)$user['id'],time());
            json_out(['ok'=>true,'plan'=>$plan],201);
        } catch (JobTransitionException $error) {
            json_out(['ok'=>false,'error'=>$error->getMessage()],409);
        }
    }
    if (preg_match('#^/api/v1/jobs/infinity-plans/([A-Za-z0-9_-]{1,64})$#',$path,$m)) {
        vc_require_admin($user);
        $plan=$store->infinityPlan($m[1]);
        if ($plan===null) json_out(['ok'=>false,'error'=>'Plan nicht gefunden.'],404);
        if ($method==='GET') json_out(['ok'=>true,'plan'=>$plan]);
        if ($method!=='POST') json_out(['ok'=>false,'error'=>'Methode nicht erlaubt.'],405);
        $input=json_in();
        if (array_diff(array_keys($input),['paused','expected_revision'])!==[] || !is_bool($input['paused'] ?? null)
            || !is_int($input['expected_revision'] ?? null) || $input['expected_revision']<0) {
            json_out(['ok'=>false,'error'=>'paused und expected_revision erforderlich.'],422);
        }
        try {
            json_out(['ok'=>true,'plan'=>$store->setInfinityPlanPaused($m[1],$input['paused'],$input['expected_revision'])]);
        } catch (JobTransitionException $error) {
            json_out(['ok'=>false,'error'=>$error->getMessage()],409);
        }
    }

    if ($path === '/api/v1/jobs/infinity-policy') {
        vc_require_admin($user);
        if ($method === 'GET') json_out(['ok'=>true,'policy'=>vc_infinity_policy($pdo)]);
        if ($method !== 'POST') json_out(['ok'=>false,'error'=>'Methode nicht erlaubt.'],405);
        $input = json_in();
        if (array_diff(array_keys($input), ['paused','expected_revision']) !== [] || !is_bool($input['paused'] ?? null)
            || !is_int($input['expected_revision'] ?? null) || $input['expected_revision'] < 0) {
            json_out(['ok'=>false,'error'=>'paused und expected_revision erforderlich.'],422);
        }
        try {
            json_out(['ok'=>true,'policy'=>vc_infinity_set_policy($pdo,$input['paused'],$input['expected_revision'],(int)$user['id'],time())]);
        } catch (JobTransitionException $error) {
            json_out(['ok'=>false,'error'=>$error->getMessage()],409);
        }
    }

    if ($path === '/api/v1/jobs/worker-performance') {
        vc_require_admin($user);
        if ($method !== 'GET') json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
        json_out(['ok' => true, 'performance' => vc_worker_performance($pdo, time())]);
    }

    if ($path === '/api/v1/jobs/optimization-policy') {
        vc_require_admin($user);
        $policy = new OptimizationDispatchPolicy($pdo);
        if ($method === 'GET') json_out(['ok' => true, 'policy' => $policy->view()]);
        if ($method !== 'POST') json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
        $input = json_in();
        $action = $input['action'] ?? null;
        $revision = $input['expected_revision'] ?? null;
        if (!is_int($revision) || $revision < 0 || !in_array($action, ['apply','rollback'], true)) {
            json_out(['ok' => false, 'error' => 'Aktion und erwartete Revision erforderlich.'], 422);
        }
        try {
            if ($action === 'apply') {
                $jobId = $input['job_id'] ?? null;
                $rule = $input['rule'] ?? null;
                $hash = $input['report_hash'] ?? null;
                if (array_diff(array_keys($input), ['action','expected_revision','job_id','rule','report_hash']) !== [] ||
                    !is_string($jobId) || !preg_match(VC_JOB_ID_PATTERN, $jobId) ||
                    !is_string($rule) || !is_string($hash) || !preg_match('/^[a-f0-9]{64}$/D', $hash)) {
                    json_out(['ok' => false, 'error' => 'Bericht, Regel und Hash erforderlich.'], 422);
                }
                $result = $policy->apply($jobId, $rule, $hash, $revision, (int)$user['id'], time());
            } else {
                if (array_diff(array_keys($input), ['action','expected_revision']) !== []) {
                    json_out(['ok' => false, 'error' => 'Ungültige Rollback-Parameter.'], 422);
                }
                $result = $policy->rollback($revision, (int)$user['id'], time());
            }
            json_out(['ok' => true, 'policy' => $result]);
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => $error->getMessage()], 409);
        }
    }

    if ($method === 'GET' && $path === '/api/v1/jobs') {
        $rows = $store->listVisible((int)$user['id'], ($user['role'] ?? '') === 'admin');
        json_out(['ok' => true, 'jobs' => array_map('vc_job_public', $rows)]);
    }

    if ($method === 'GET' && $path === '/api/v1/jobs/dead-letter') {
        vc_require_admin($user);
        $rows = $store->deadLetters(100);
        json_out(['ok' => true, 'jobs' => array_map(static fn(array $job): array => vc_job_detail($store, $job), $rows)]);
    }

    if ($method === 'GET' && preg_match('#^/api/v1/jobs/([A-Za-z0-9_-]{1,64})$#', $path, $m)) {
        $job = $store->get($m[1]);
        if ($job === null) {
            json_out(['ok' => false, 'error' => 'Job nicht gefunden.'], 404);
        }
        if (!vc_job_may_read($job, $user)) {
            json_out(['ok' => false, 'error' => 'Kein Zugriff auf diesen Job.'], 403);
        }
        json_out(['ok' => true, 'job' => vc_job_detail($store, $job)]);
    }

    if (preg_match('#^/api/v1/jobs/([A-Za-z0-9_-]{1,64})/optimization-review$#', $path, $m)) {
        if (!in_array($method, ['GET', 'POST'], true)) {
            json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
        }
        if ($method === 'POST') vc_require_admin($user);
        $job = $store->get($m[1]);
        if ($job === null) {
            json_out(['ok' => false, 'error' => 'Job nicht gefunden.'], 404);
        }
        if (!vc_job_may_read($job, $user)) {
            json_out(['ok' => false, 'error' => 'Kein Zugriff auf diesen Job.'], 403);
        }
        $reviews = new OptimizationReviewStore($pdo);
        try {
            if ($method === 'POST') {
                $input = json_in();
                $rule = $input['rule'] ?? null;
                $decision = $input['decision'] ?? null;
                $hash = $input['report_hash'] ?? null;
                if (array_diff(array_keys($input), ['rule', 'decision', 'report_hash']) !== [] ||
                    !is_string($rule) || !is_string($decision) ||
                    !in_array($decision, ['approved_for_planning', 'rejected'], true) ||
                    !is_string($hash) || !preg_match('/^[a-f0-9]{64}$/D', $hash)) {
                    json_out(['ok' => false, 'error' => 'Regel, Entscheidung und Berichtshash erforderlich.'], 422);
                }
                $reviews->decide($m[1], $rule, $decision, $hash, (int)$user['id'], time());
            }
            json_out(['ok' => true, 'review' => $reviews->preview($m[1])]);
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => $error->getMessage()], 409);
        }
    }

    if ($method === 'POST' && $path === '/api/v1/jobs') {
        vc_require_admin($user);
        $input = json_in();
        $jobId = trim((string)($input['id'] ?? ''));
        $maxAttempts = array_key_exists('max_attempts', $input) ? $input['max_attempts'] : 3;
        $kind = array_key_exists('kind', $input) ? $input['kind'] : 'generic';
        $payload = array_key_exists('payload', $input) ? $input['payload'] : [];
        if (!preg_match(VC_JOB_ID_PATTERN, $jobId) || !is_int($maxAttempts) || $maxAttempts < 1 || $maxAttempts > 10) {
            json_out(['ok' => false, 'error' => 'Ungültige Eingaben: id (1–64 Zeichen, A–Z, 0–9, _ -) und max_attempts (1–10).'], 422);
        }
        if (!is_string($kind) || !job_kind_valid($kind)) {
            json_out(['ok' => false, 'error' => 'Ungültiger Job-Typ (a–z, 0–9, _, höchstens 32 Zeichen).'], 422);
        }
        if (!is_array($payload) || strlen((string)json_encode($payload)) > 16384) {
            json_out(['ok' => false, 'error' => 'payload muss ein Objekt unter 16 KiB sein.'], 422);
        }
        if ($kind === 'llm_inference' && ($payload['model'] ?? null) === 'gpt-6.3-astra' && $maxAttempts !== 1) {
            json_out(['ok' => false, 'error' => 'Astra-Guthabenaufträge benötigen max_attempts=1.'], 422);
        }
        if (!vc_infinity_payload_valid($kind,$payload,$maxAttempts)) json_out(['ok'=>false,'error'=>'Ungültiger Infinity-Auftrag oder Versuchslimit.'],422);
        try {
            $store->create($jobId, $maxAttempts, time(), (int)$user['id'], $kind, $payload);
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => $error->getMessage()], 409);
        } catch (PDOException $error) {
            json_out(['ok' => false, 'error' => 'Ein Job mit dieser ID existiert bereits.'], 409);
        }
        json_out(['ok' => true, 'job' => vc_job_public($store->get($jobId))], 201);
    }

    if ($method === 'POST' && preg_match('#^/api/v1/jobs/([A-Za-z0-9_-]{1,64})/(cancel|restart|requeue)$#', $path, $m)) {
        vc_require_admin($user);
        $job = $store->get($m[1]);
        if ($job === null) {
            json_out(['ok' => false, 'error' => 'Job nicht gefunden.'], 404);
        }
        try {
            $job = $m[2] === 'requeue'
                ? $store->requeue($m[1], time())
                : $store->request($m[1], $m[2], time());
        } catch (JobTransitionException $error) {
            json_out(['ok' => false, 'error' => 'Diese Aktion ist im aktuellen Job-Zustand nicht möglich.'], 409);
        }
        json_out(['ok' => true, 'job' => vc_job_detail($store, $job)]);
    }

    json_out(['ok' => false, 'error' => 'API-Route nicht gefunden.'], 404);
}
