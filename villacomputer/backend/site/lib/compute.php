<?php
declare(strict_types=1);

require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/enrollment.php';

function vc_compute_schema(PDO $pdo): void {
    $pdo->exec("CREATE TABLE IF NOT EXISTS vc_workers (
        worker TEXT PRIMARY KEY,
        last_seen INTEGER NOT NULL,
        cpu_count INTEGER NOT NULL,
        memory_mb INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS vc_worker_metrics (
        worker TEXT PRIMARY KEY REFERENCES vc_workers(worker) ON DELETE CASCADE,
        cpu_pct INTEGER CHECK(cpu_pct BETWEEN 0 AND 100),
        available_mb INTEGER CHECK(available_mb >= 0)
    );
    CREATE TABLE IF NOT EXISTS vc_intake (
        worker TEXT PRIMARY KEY REFERENCES vc_workers(worker) ON DELETE CASCADE,
        paused INTEGER NOT NULL CHECK(paused IN (0,1))
    );
    CREATE TABLE IF NOT EXISTS vc_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind = 'diagnostics'),
        status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','completed')),
        worker TEXT REFERENCES vc_workers(worker),
        lease_hash TEXT,
        lease_until INTEGER,
        output TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS vc_jobs_owner ON vc_jobs(owner_id, id);
    CREATE INDEX IF NOT EXISTS vc_jobs_pending ON vc_jobs(id) WHERE status <> 'completed';
    CREATE UNIQUE INDEX IF NOT EXISTS vc_jobs_active ON vc_jobs(worker) WHERE status = 'running';");
    vc_access_schema($pdo);
}

function vc_worker_key(): string {
    $key = (string)getenv('VC_WORKER_KEY');
    return preg_match('/^[!-~]{32,256}$/D', $key) ? $key : '';
}

// Claim at most one job per worker. Only the successful claimant receives
// the lease secret, so a stale process using the same name cannot finish it.
function vc_heartbeat(PDO $pdo, string $worker, int $cpu, int $memory, ?int $cpuPct = null, ?int $available = null): ?array {
    vc_begin_worker_write($pdo, $worker);
    try {
        $now = time();
        $pdo->prepare('INSERT INTO vc_workers(worker, last_seen, cpu_count, memory_mb)
            VALUES (?, ?, ?, ?) ON CONFLICT(worker) DO UPDATE SET last_seen=excluded.last_seen,
            cpu_count=excluded.cpu_count, memory_mb=excluded.memory_mb')
            ->execute([$worker, $now, $cpu, $memory]);
        // A missing measurement must not carry over from an older heartbeat.
        $pdo->prepare('INSERT INTO vc_worker_metrics(worker, cpu_pct, available_mb)
            VALUES (?, ?, ?) ON CONFLICT(worker) DO UPDATE SET
            cpu_pct=excluded.cpu_pct, available_mb=excluded.available_mb')
            ->execute([$worker, $cpuPct, $available]);
        $pdo->prepare("UPDATE vc_jobs SET status='queued', worker=NULL, lease_hash=NULL, lease_until=NULL
            WHERE status='running' AND lease_until <= ?")->execute([$now]);
        $query = $pdo->prepare("SELECT id, kind FROM vc_jobs WHERE status='queued'
            AND NOT EXISTS (SELECT 1 FROM vc_jobs WHERE status='running' AND worker=?)
            AND NOT EXISTS (SELECT 1 FROM vc_intake WHERE worker=? AND paused=1)
            ORDER BY id LIMIT 1");
        $query->execute([$worker, $worker]);
        $job = $query->fetch(PDO::FETCH_ASSOC);
        $query->closeCursor();
        if ($job) {
            $job['lease'] = bin2hex(random_bytes(16));
            $pdo->prepare("UPDATE vc_jobs SET status='running', worker=?, lease_hash=?, lease_until=? WHERE id=?")
                ->execute([$worker, hash('sha256', $job['lease']), $now + 60, $job['id']]);
        }
        $pdo->exec('COMMIT');
        return $job ?: null;
    } catch (Throwable $e) {
        $pdo->exec('ROLLBACK');
        throw $e;
    }
}

function vc_compute(PDO $pdo, string $path, string $method): void {
    $prefix = '/api/v1/compute/';
    if (!str_starts_with($path, $prefix)) return;
    $route = substr($path, strlen($prefix));
    if (!in_array($route, ['heartbeat', 'result', 'jobs', 'status', 'intake', 'invite', 'enroll', 'revoke'], true)) {
        json_out(['ok' => false, 'error' => 'Unbekannte Compute-Route.'], 404);
    }
    if ($method !== ($route === 'status' ? 'GET' : 'POST')) {
        json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
    }
    if ($route === 'enroll') {
        vc_compute_schema($pdo);
        vc_enrollment($pdo, $route);
    }
    if ($route === 'heartbeat' || $route === 'result') {
        vc_compute_schema($pdo);
        $input = json_in();
        $worker = $input['worker'] ?? null;
        if (!vc_worker_authorized($pdo, is_string($worker) ? $worker : '')) {
            json_out(['ok' => false, 'error' => 'Ungültiger Worker-Zugang.'], 401);
        }
        if (!is_string($worker) || !preg_match('/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/D', $worker)) {
            json_out(['ok' => false, 'error' => 'Ungültige Worker-ID.'], 422);
        }
        if ($route === 'heartbeat') {
            $cpu = $input['cpu_count'] ?? null;
            $memory = $input['memory_mb'] ?? null;
            $cpuPct = $input['cpu_pct'] ?? null;
            $available = $input['available_mb'] ?? null;
            if (!is_int($cpu) || $cpu < 1 || $cpu > 65536 ||
                !is_int($memory) || $memory < 0 || $memory > 2147483647 ||
                (array_key_exists('cpu_pct', $input) && (!is_int($cpuPct) || $cpuPct < 0 || $cpuPct > 100)) ||
                (array_key_exists('available_mb', $input) && (!is_int($available) || $available < 0 || $available > $memory))) {
                json_out(['ok' => false, 'error' => 'Ungültige Hardwaredaten.'], 422);
            }
            json_out(['ok' => true, 'job' => vc_heartbeat($pdo, $worker, $cpu, $memory, $cpuPct, $available)]);
        }

        $id = $input['id'] ?? null;
        $output = $input['output'] ?? null;
        $lease = $input['lease'] ?? null;
        if (!is_int($id) || $id < 1 || !is_string($output) || trim($output) === '' || strlen($output) > 8192 ||
            !is_string($lease) || !preg_match('/^[a-f0-9]{32}$/D', $lease)) {
            json_out(['ok' => false, 'error' => 'Ungültiges Auftragsergebnis.'], 422);
        }
        // Identical retries after a lost response succeed without permitting edits.
        $update = $pdo->prepare("UPDATE vc_jobs SET status='completed', output=?, lease_until=NULL
            WHERE id=? AND worker=? AND lease_hash=? AND (
                (status='running' AND lease_until > CAST(strftime('%s','now') AS INTEGER))
                OR (status='completed' AND output=?))");
        vc_begin_worker_write($pdo, $worker);
        try {
            $update->execute([$output, $id, $worker, hash('sha256', $lease), $output]);
            $pdo->exec('COMMIT');
        } catch (Throwable $e) {
            $pdo->exec('ROLLBACK');
            throw $e;
        }
        if ($update->rowCount() !== 1) {
            json_out(['ok' => false, 'error' => 'Auftragszuweisung ungültig oder abgelaufen.'], 409);
        }
        json_out(['ok' => true]);
    }

    $user = auth_require_user();
    if ($user['role'] !== 'admin') {
        json_out(['ok' => false, 'error' => 'Administratorzugriff erforderlich.'], 403);
    }
    vc_compute_schema($pdo);
    if ($route === 'invite' || $route === 'revoke') {
        vc_enrollment($pdo, $route);
    }
    if ($route === 'intake') {
        $input = json_in();
        $worker = $input['worker'] ?? null;
        $paused = $input['paused'] ?? null;
        if (!is_string($worker) || !preg_match('/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/D', $worker) || !is_bool($paused)) {
            json_out(['ok' => false, 'error' => 'Worker-ID und boolescher Pausenstatus erforderlich.'], 422);
        }
        $update = $pdo->prepare('INSERT INTO vc_intake(worker, paused)
            SELECT worker, ? FROM vc_workers WHERE worker=?
            ON CONFLICT(worker) DO UPDATE SET paused=excluded.paused');
        $update->execute([(int)$paused, $worker]);
        if ($update->rowCount() !== 1) {
            json_out(['ok' => false, 'error' => 'Worker unbekannt.'], 404);
        }
        json_out(['ok' => true, 'worker' => $worker, 'paused' => $paused]);
    }
    if ($route === 'jobs') {
        if ((json_in()['kind'] ?? null) !== 'diagnostics') {
            json_out(['ok' => false, 'error' => 'Nur diagnostics ist verfügbar.'], 422);
        }
        if (!vc_compute_configured($pdo)) {
            json_out(['ok' => false, 'error' => 'Worker-Zugang ist nicht konfiguriert.'], 503);
        }
        $pdo->prepare("INSERT INTO vc_jobs (owner_id, kind) VALUES (?, 'diagnostics')")->execute([$user['id']]);
        json_out(['ok' => true, 'id' => (int)$pdo->lastInsertId(), 'status' => 'queued'], 201);
    }

    $now = time();
    $workers = $pdo->query("SELECT COALESCE(access,'shared') AS access, worker, last_seen, cpu_count, memory_mb, cpu_pct, available_mb, COALESCE(paused,0) AS paused
        FROM vc_workers LEFT JOIN vc_intake USING(worker) LEFT JOIN vc_worker_metrics USING(worker) LEFT JOIN vc_access USING(worker)
        ORDER BY last_seen DESC, worker LIMIT 100")->fetchAll(PDO::FETCH_ASSOC);
    foreach ($workers as $i => $row) {
        $workers[$i]['paused'] = (bool)$row['paused'];
    }
    $jobs = $pdo->prepare("SELECT id, kind, output,
        CASE WHEN status='running' AND lease_until <= ? THEN 'queued' ELSE status END AS status,
        CASE WHEN lease_until <= ? THEN '' ELSE COALESCE(worker, '') END AS worker
        FROM vc_jobs WHERE owner_id=? ORDER BY id DESC LIMIT 100");
    $jobs->execute([$now, $now, $user['id']]);
    json_out(['ok' => true, 'server_time' => $now, 'workers' => $workers, 'jobs' => $jobs->fetchAll(PDO::FETCH_ASSOC)]);
}

function vc_compute_online(PDO $pdo): int {
    vc_compute_schema($pdo);
    $query = $pdo->prepare("SELECT COUNT(*) FROM vc_workers LEFT JOIN vc_access USING(worker)
        WHERE last_seen > ? AND (access='individual' OR (access IS NULL AND ?='1'))");
    $query->execute([time() - 60, vc_worker_key() === '' ? '0' : '1']);
    return (int)$query->fetchColumn();
}
