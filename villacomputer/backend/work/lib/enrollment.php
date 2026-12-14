<?php
declare(strict_types=1);

// A row permanently reserves this ID against shared-key authentication,
// including after revocation or expiry of an unclaimed invitation.
function vc_access_schema(PDO $pdo): void {
    $pdo->exec("CREATE TABLE IF NOT EXISTS vc_access (
        worker TEXT PRIMARY KEY REFERENCES vc_workers(worker) ON DELETE CASCADE,
        access TEXT NOT NULL CHECK(access IN ('invited','individual','revoked')),
        code_hash TEXT,
        expires_at INTEGER,
        key_hash TEXT
    )");
}

function vc_compute_configured(PDO $pdo): bool {
    if (vc_worker_key() !== '') return true;
    vc_compute_schema($pdo);
    return (bool)$pdo->query("SELECT 1 FROM vc_access WHERE access='individual' LIMIT 1")->fetchColumn();
}

function vc_worker_bearer(): string {
    $auth = $_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '';
    return preg_match('/^Bearer ([!-~]{32,256})$/iD', $auth, $matches) ? $matches[1] : '';
}

function vc_worker_authorized(PDO $pdo, string $worker): bool {
    $secret = vc_worker_bearer();
    if ($secret === '') return false;
    $query = $pdo->prepare('SELECT access,key_hash FROM vc_access WHERE worker=?');
    $query->execute([$worker]);
    $row = $query->fetch(PDO::FETCH_ASSOC);
    if (!$row) return hash_equals(vc_worker_key(), $secret);
    return $row['access'] === 'individual' && hash_equals($row['key_hash'], hash('sha256', $secret));
}

// Acquire the same write lock as invitation and revocation before checking
// the key, so neither job claims nor results can race an access change.
function vc_begin_worker_write(PDO $pdo, string $worker): void {
    $pdo->exec('BEGIN IMMEDIATE');
    if (!vc_worker_authorized($pdo, $worker)) {
        $pdo->exec('ROLLBACK');
        json_out(['ok' => false, 'error' => 'Ungültiger Worker-Zugang.'], 401);
    }
}

function vc_enrollment(PDO $pdo, string $route): never {
    $worker = json_in()['worker'] ?? null;
    if (!is_string($worker) || !preg_match('/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/D', $worker)) {
        json_out(['ok' => false, 'error' => 'Ungültige Worker-ID.'], 422);
    }
    if ($route === 'enroll') {
        $key = bin2hex(random_bytes(32));
        $claim = $pdo->prepare("UPDATE vc_access SET access='individual', key_hash=?, code_hash=NULL, expires_at=NULL
            WHERE worker=? AND access='invited' AND code_hash=? AND expires_at > CAST(strftime('%s','now') AS INTEGER)");
        $claim->execute([hash('sha256', $key), $worker, hash('sha256', vc_worker_bearer())]);
        if ($claim->rowCount() !== 1) {
            json_out(['ok' => false, 'error' => 'Einladung ungültig oder abgelaufen.'], 401);
        }
        json_out(['ok' => true, 'key' => $key], 201);
    }

    $pdo->exec('BEGIN IMMEDIATE');
    try {
        $invite = $route === 'invite';
        $code = $invite ? bin2hex(random_bytes(32)) : null;
        if ($invite) {
            $pdo->prepare('INSERT OR IGNORE INTO vc_workers(worker,last_seen,cpu_count,memory_mb) VALUES (?,0,0,0)')
                ->execute([$worker]);
        }
        $save = $pdo->prepare('INSERT INTO vc_access(worker,access,code_hash,expires_at)
            SELECT worker,?,?,? FROM vc_workers WHERE worker=?
            ON CONFLICT(worker) DO UPDATE SET access=excluded.access, code_hash=excluded.code_hash,
            expires_at=excluded.expires_at, key_hash=NULL');
        $save->execute([$invite ? 'invited' : 'revoked', $invite ? hash('sha256', $code) : null,
            $invite ? time() + 600 : null, $worker]);
        if ($save->rowCount() !== 1) {
            $pdo->exec('ROLLBACK');
            json_out(['ok' => false, 'error' => 'Worker unbekannt.'], 404);
        }
        $pdo->prepare('UPDATE vc_workers SET last_seen=0, cpu_count=0, memory_mb=0 WHERE worker=?')->execute([$worker]);
        $pdo->prepare('DELETE FROM vc_worker_metrics WHERE worker=?')->execute([$worker]);
        $pdo->prepare("UPDATE vc_jobs SET status='queued', worker=NULL, lease_hash=NULL, lease_until=NULL
            WHERE worker=? AND status='running'")->execute([$worker]);
        $pdo->exec('COMMIT');
    } catch (Throwable $e) {
        $pdo->exec('ROLLBACK');
        throw $e;
    }
    if ($invite) json_out(['ok' => true, 'code' => $code], 201);
    json_out(['ok' => true]);
}
