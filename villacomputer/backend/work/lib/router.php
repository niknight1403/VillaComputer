<?php
declare(strict_types=1);

require_once __DIR__ . '/db.php';
require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/schema.php';
require_once __DIR__ . '/compute.php';
require_once __DIR__ . '/jobs_api.php';
require_once __DIR__ . '/projects_api.php';

/** Public view of a job: no worker id, no lease times. */
function vc_job_public(array $job): array {
    return [
        'id' => (string)$job['id'],
        'state' => (string)$job['state'],
        'title' => (string)$job['id'],
        // The job store has no type or priority column: it is a single generic
        // queue ordered by updated_at. Report that fact instead of inventing a
        // label, so clients never display a fabricated priority.
        'job_type' => 'generic',
        'priority' => 'FIFO',
        'status' => match ($job['state']) {
            JOB_QUEUED => 'WARTEND', JOB_LEASED => 'ZUGEWIESEN',
            JOB_RUNNING => 'LÄUFT', JOB_FAILED => 'FEHLER',
            JOB_CANCEL_REQUESTED => 'ABBRUCH ANGEFORDERT',
            JOB_CANCELLED => 'ABGEBROCHEN', JOB_SUCCEEDED => 'ABGESCHLOSSEN',
            default => (string)$job['state'],
        },
        'progress_pct' => (int)round(100 * $job['progress']),
        'attempts' => (int)$job['attempts'],
        'max_attempts' => (int)$job['max_attempts'],
        'kind' => (string)($job['kind'] ?? 'generic'),
        'dead_lettered' => ($job['dead_lettered_at'] ?? null) !== null,
        'progress' => (float)$job['progress'],
        'updated_at' => (int)$job['updated_at'],
    ];
}

function vc_build_state(PDO $pdo, ?array $user = null): array {
    $store = new JobStore($pdo);
    $userId = isset($user['id']) ? (int)$user['id'] : null;
    $isAdmin = ($user['role'] ?? '') === 'admin';
    $pageSize = 100;
    $jobRows = $store->listVisible($userId, $isAdmin, $pageSize);
    $jobCounts = count($jobRows) < $pageSize
        ? array_count_values(array_column($jobRows, 'state'))
        : $store->visibleStateCounts($userId, $isAdmin);
    return [
        'ok' => true,
        'server_time' => time(),
        'backend' => [
            'name' => 'VillaComputer Backend',
            'engine' => 'PHP ' . PHP_VERSION . ' + PDO SQLite',
            'cluster_id' => 'NOT_CONFIGURED',
        ],
        'user' => $user,
        'summary' => [
            'nodes_total' => 0,
            'nodes_online' => 0,
            'nodes_warning' => 0,
            'nodes_offline' => 0,
            'avg_cpu_pct' => 0,
            'avg_gpu_pct' => 0,
            'jobs_running' => (int)($jobCounts[JOB_RUNNING] ?? 0),
            'jobs_queued' => (int)($jobCounts[JOB_QUEUED] ?? 0),
            'jobs_failed' => (int)($jobCounts[JOB_FAILED] ?? 0),
            'total_cost_eur' => 0.0,
            'open_alerts' => 0,
            'active_tunnels' => 0,
        ],
        'nodes' => [],
        'jobs' => array_map('vc_job_public', $jobRows),
        'logs' => [],
        'topology_links' => [],
        'cascade_providers' => [],
        'routing_rules' => [],
        'ephemeral_runners' => [],
        'tunnels' => [],
        'checkpoints' => [],
        'evaluations' => [],
        'alerts' => [],
    ];
}

function vc_apply_mutation(PDO $pdo, string $endpoint, array $in, ?string $mutationId = null): array {
    return [
        'ok' => false,
        'error' => 'NOT_CONFIGURED: Kein authentifizierter Worker oder Runtime bestätigt diese Operation.',
    ];
}

function vc_handle_request(): never {
    cors_json_headers();
    $pdo = vc_init_schema();
    $method = strtoupper((string)($_SERVER['REQUEST_METHOD'] ?? 'GET'));
    $path = (string)parse_url((string)($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH);
    if (isset($_GET['route']) && is_string($_GET['route'])) $path = '/' . ltrim($_GET['route'], '/');
    $path = preg_replace('#^/projects/[^/]+/site#', '', $path) ?: '/';

    vc_compute($pdo, $path, $method);
    if ($path === '/api/v1/health' && $method === 'GET') {
        $configured = vc_compute_configured($pdo);
        $online = $configured && vc_compute_online($pdo) > 0;
        // The build writes a public commit hash, never a request parameter or runtime secret.
        $file = __DIR__ . '/build-revision.txt';
        $revision = is_readable($file) ? file_get_contents($file, false, null, 0, 42) : false;
        json_out([
            'ok' => true,
            'service' => 'VillaComputer Backend',
            ...(is_string($revision) && preg_match('/\A[0-9a-f]{40}\n?\z/', $revision)
                ? ['build_revision' => rtrim($revision, "\n")] : []),
            'status' => 'DEGRADED',
            'schema_version' => '1.3',
            'php_version' => PHP_VERSION,
            'sqlite_driver' => in_array('sqlite', PDO::getAvailableDrivers(), true) ? 'pdo_sqlite' : 'unavailable',
            'server_time' => time(),
            'capabilities' => [
                'compute_workers' => $online ? 'ONLINE' : ($configured ? 'OFFLINE' : 'NOT_CONFIGURED'),
                'llm_inference' => 'NOT_CONFIGURED',
                'job_execution' => $online ? 'DIAGNOSTICS_ONLY' : 'NOT_AVAILABLE',
            ],
        ]);
    }

    if ($path === '/api/v1/auth/demo') {
        json_out(['ok' => false, 'error' => 'Demo-Anmeldung wurde entfernt.'], 410);
    }

    if ($path === '/api/v1/auth/bootstrap' && $method === 'POST') {
        $bootstrapSecret = trim((string)(getenv('VC_ADMIN_BOOTSTRAP_TOKEN') ?: ''));
        $bootstrapUsername = (string)(getenv('VC_ADMIN_BOOTSTRAP_USERNAME') ?: 'niknight1403');
        if (strlen($bootstrapSecret) < 32 || !preg_match('/^[A-Za-z0-9_.-]{3,64}$/D', $bootstrapUsername)) {
            json_out(['ok' => false, 'error' => 'Admin-Bootstrap ist serverseitig nicht konfiguriert.'], 503);
        }
        if (auth_login_is_blocked('__admin_bootstrap__')) {
            json_out(['ok' => false, 'error' => 'Zu viele Bootstrap-Versuche. Bitte später erneut versuchen.'], 429);
        }
        $providedSecret = (string)($_SERVER['HTTP_X_VC_BOOTSTRAP_TOKEN'] ?? '');
        if ($providedSecret === '' || !hash_equals($bootstrapSecret, $providedSecret)) {
            auth_record_login_failure('__admin_bootstrap__');
            json_out(['ok' => false, 'error' => 'Bootstrap nicht autorisiert.'], 401);
        }

        $input = json_in();
        $username = trim((string)($input['username'] ?? ''));
        $password = (string)($input['password'] ?? '');
        $email = trim((string)($input['email'] ?? ''));
        $displayName = trim((string)($input['display_name'] ?? $username));
        if (!hash_equals($bootstrapUsername, $username)) {
            auth_record_login_failure('__admin_bootstrap__');
            json_out(['ok' => false, 'error' => 'Bootstrap nicht autorisiert.'], 401);
        }
        if (strlen($password) < 12 || strlen($password) > 72 || str_contains($password, "\0")
            || ($email !== '' && (!filter_var($email, FILTER_VALIDATE_EMAIL) || strlen($email) > 254))
            || $displayName === '' || strlen($displayName) > 120) {
            json_out(['ok' => false, 'error' => 'Ungültige Eingaben. Passwort: 12–72 UTF-8-Bytes.'], 422);
        }

        try {
            $pdo->exec('BEGIN IMMEDIATE');
            if ((int)$pdo->query('SELECT COUNT(*) FROM users')->fetchColumn() !== 0) {
                $pdo->exec('ROLLBACK');
                json_out(['ok' => false, 'error' => 'Admin-Bootstrap wurde bereits abgeschlossen.'], 409);
            }
            $stmt = $pdo->prepare('INSERT INTO users (username, email, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?)');
            $stmt->execute([$username, $email !== '' ? $email : null, $displayName, password_hash($password, PASSWORD_DEFAULT), 'admin', time()]);
            $userId = (int)$pdo->lastInsertId();
            $token = auth_issue_token($userId, 'Admin-Bootstrap');
            $pdo->exec('COMMIT');
            auth_clear_login_failures('__admin_bootstrap__');
            json_out(['ok' => true, 'token' => $token, 'user' => [
                'id' => $userId,
                'username' => $username,
                'email' => $email !== '' ? $email : null,
                'display_name' => $displayName,
                'role' => 'admin',
            ]], 201);
        } catch (PDOException $error) {
            if ($pdo->inTransaction()) $pdo->exec('ROLLBACK');
            if (str_contains(strtolower($error->getMessage()), 'unique')) {
                json_out(['ok' => false, 'error' => 'Benutzername oder E-Mail ist bereits vergeben.'], 409);
            }
            json_out(['ok' => false, 'error' => 'Admin-Bootstrap konnte nicht abgeschlossen werden.'], 500);
        }
    }

    if ($path === '/api/v1/auth/register' && $method === 'POST') {
        json_out(['ok' => false, 'error' => 'Kontoregistrierung ist bis zur Einrichtung eines einmaligen Admin-Bootstraps deaktiviert.'], 503);
    }

    if ($path === '/api/v1/auth/login' && $method === 'POST') {
        $input = json_in();
        $username = trim((string)($input['username'] ?? ''));
        $password = (string)($input['password'] ?? '');
        $deviceId = trim((string)($input['device_id'] ?? ''));
        $deviceName = trim((string)($input['device_name'] ?? 'Android-Konsole'));
        if ($username === '' || strlen($username) > 120 || strlen($password) > 1024) {
            json_out(['ok' => false, 'error' => 'Ungültige Zugangsdaten.'], 401);
        }
        if (auth_login_is_blocked($username)) {
            json_out(['ok' => false, 'error' => 'Zu viele Anmeldeversuche. Bitte später erneut versuchen.'], 429);
        }
        $stmt = $pdo->prepare('SELECT * FROM users WHERE username = ? OR email = ? LIMIT 1');
        $stmt->execute([$username, $username]);
        $account = $stmt->fetch();
        if (!$account || !password_verify($password, (string)$account['password_hash'])) {
            auth_record_login_failure($username);
            json_out(['ok' => false, 'error' => 'Ungültige Zugangsdaten.'], 401);
        }
        auth_clear_login_failures($username);
        if ($deviceId !== '' && strlen($deviceId) <= 160) {
            $pdo->prepare('INSERT INTO devices (device_id, user_id, device_name, platform, app_version, last_seen_at) VALUES (?, ?, ?, "Android", "1.0", ?) ON CONFLICT(device_id) DO UPDATE SET device_name = excluded.device_name, last_seen_at = excluded.last_seen_at WHERE devices.user_id = excluded.user_id')
                ->execute([$deviceId, (int)$account['id'], substr($deviceName, 0, 120), time()]);
        }
        $token = auth_issue_token((int)$account['id'], $deviceName);
        json_out([
            'ok' => true,
            'token' => $token,
            'user' => [
                'id' => (int)$account['id'],
                'username' => $account['username'],
                'display_name' => $account['display_name'],
                'role' => $account['role'],
            ],
        ]);
    }

    if ($path === '/api/v1/auth/me' && $method === 'GET') {
        json_out(['ok' => true, 'user' => auth_require_user()]);
    }

    if ($path === '/api/v1/auth/logout' && $method === 'POST') {
        $token = auth_bearer_token();
        if ($token !== '') auth_revoke_token($token);
        json_out(['ok' => true, 'message' => 'Sitzung widerrufen.']);
    }

    if ($path === '/api/v1/state' && $method === 'GET') {
        $user = auth_require_user();
        json_out(vc_build_state($pdo, $user));
    }

    vc_projects_api($pdo, $path, $method);

    // The whole job surface (user intents, worker claim/event/checkpoint protocol)
    // lives in jobs_api.php. It authenticates workers against their own key and
    // users against their session, and it never sets a terminal state itself.
    vc_jobs_api($pdo, $path, $method);

    if ($method === 'POST' && $path === '/api/v1/sync') {
        auth_require_user();
        json_out(['ok' => false, 'error' => 'NOT_CONFIGURED: Mutation-Synchronisierung ist bis zur Runtime-Verbindung deaktiviert.'], 503);
    }

    if ($method === 'POST' && str_starts_with($path, '/api/v1/')) {
        auth_require_user();
        json_out(['ok' => false, 'error' => 'NOT_CONFIGURED: Keine reale Runtime bestätigt diese Operation.'], 503);
    }

    json_out(['ok' => false, 'error' => 'API-Route nicht gefunden.'], 404);
}
