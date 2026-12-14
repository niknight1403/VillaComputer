<?php
declare(strict_types=1);

require_once __DIR__ . '/db.php';

function auth_init(): PDO {
    $pdo = db();
    $pdo->exec('CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        email TEXT UNIQUE COLLATE NOCASE,
        display_name TEXT NOT NULL DEFAULT "",
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT "operator",
        created_at INTEGER NOT NULL
    )');
    $pdo->exec('CREATE TABLE IF NOT EXISTS auth_tokens_secure (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        device_name TEXT NOT NULL DEFAULT "Android-Konsole",
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL
    )');
    $pdo->exec('CREATE TABLE IF NOT EXISTS devices (
        device_id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        device_name TEXT NOT NULL,
        platform TEXT NOT NULL DEFAULT "Android",
        app_version TEXT NOT NULL DEFAULT "1.0",
        last_seen_at INTEGER NOT NULL
    )');
    $pdo->exec('CREATE TABLE IF NOT EXISTS auth_login_attempts (
        identity_hash TEXT PRIMARY KEY,
        attempts INTEGER NOT NULL,
        window_started_at INTEGER NOT NULL,
        blocked_until INTEGER NOT NULL DEFAULT 0
    )');
    return $pdo;
}

function auth_bearer_token(): string {
    $hdr = $_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '';
    if ($hdr === '' && function_exists('getallheaders')) {
        foreach ((array)getallheaders() as $key => $value) {
            if (strtolower((string)$key) === 'authorization') {
                $hdr = (string)$value;
                break;
            }
        }
    }
    return preg_match('/^Bearer\s+([A-Fa-f0-9]{48})$/', trim($hdr), $match) ? $match[1] : '';
}

function auth_revoke_token(string $token): void {
    if ($token === '') return;
    $pdo = auth_init();
    $pdo->prepare('DELETE FROM auth_tokens_secure WHERE token_hash = ?')->execute([hash('sha256', $token)]);
    // Invalidate pre-upgrade raw-token sessions without accepting them.
    try {
        $pdo->prepare('DELETE FROM auth_tokens WHERE token = ?')->execute([$token]);
    } catch (PDOException $ignored) {
        // The legacy table is absent on new installations.
    }
}

/**
 * Revokes every active session of one user, e.g. after a password change.
 * Returns the number of sessions removed. The user record is not touched.
 */
function auth_revoke_all_for_user(int $userId): int {
    $stmt = auth_init()->prepare('DELETE FROM auth_tokens_secure WHERE user_id = ?');
    $stmt->execute([$userId]);
    return $stmt->rowCount();
}

function auth_issue_token(int $userId, string $deviceName = 'Android-Konsole', int $ttlSeconds = 3600): string {
    $pdo = auth_init();
    $token = bin2hex(random_bytes(24));
    $now = time();
    $pdo->prepare('INSERT INTO auth_tokens_secure (token_hash, user_id, device_name, created_at, expires_at) VALUES (?, ?, ?, ?, ?)')
        ->execute([hash('sha256', $token), $userId, substr($deviceName, 0, 120), $now, $now + $ttlSeconds]);
    return $token;
}

function auth_login_identity(string $username): string {
    $remote = (string)($_SERVER['REMOTE_ADDR'] ?? 'unknown');
    return hash('sha256', strtolower(trim($username)) . "\0" . $remote);
}

function auth_login_is_blocked(string $username): bool {
    $stmt = auth_init()->prepare('SELECT blocked_until FROM auth_login_attempts WHERE identity_hash = ?');
    $stmt->execute([auth_login_identity($username)]);
    return (int)$stmt->fetchColumn() > time();
}

function auth_record_login_failure(string $username): void {
    $pdo = auth_init();
    $key = auth_login_identity($username);
    $now = time();
    // One atomic SQLite statement: concurrent failures must not overwrite
    // each other's counter. An active block is not extended by late requests.
    $pdo->prepare('INSERT INTO auth_login_attempts
        (identity_hash, attempts, window_started_at, blocked_until)
        VALUES (?, 1, ?, 0)
        ON CONFLICT(identity_hash) DO UPDATE SET
            attempts = CASE
                WHEN blocked_until > excluded.window_started_at THEN attempts
                WHEN window_started_at <= excluded.window_started_at - 900 THEN 1
                ELSE attempts + 1 END,
            window_started_at = CASE
                WHEN blocked_until > excluded.window_started_at THEN window_started_at
                WHEN window_started_at <= excluded.window_started_at - 900 THEN excluded.window_started_at
                ELSE window_started_at END,
            blocked_until = CASE
                WHEN blocked_until > excluded.window_started_at THEN blocked_until
                WHEN window_started_at <= excluded.window_started_at - 900 THEN 0
                WHEN attempts >= 9 THEN excluded.window_started_at + 900
                ELSE 0 END')
        ->execute([$key, $now]);
}

function auth_clear_login_failures(string $username): void {
    auth_init()->prepare('DELETE FROM auth_login_attempts WHERE identity_hash = ?')->execute([auth_login_identity($username)]);
}

function auth_current_user(): ?array {
    $token = auth_bearer_token();
    if ($token === '') return null;
    $stmt = auth_init()->prepare('SELECT u.id, u.username, u.email, u.display_name, u.role, u.created_at
        FROM auth_tokens_secure t JOIN users u ON u.id = t.user_id
        WHERE t.token_hash = ? AND t.expires_at > ?');
    $stmt->execute([hash('sha256', $token), time()]);
    $user = $stmt->fetch();
    return $user ?: null;
}

function auth_require_user(): array {
    $user = auth_current_user();
    if (!$user) json_out(['ok' => false, 'error' => 'Nicht autorisiert – gültiges Bearer-Token erforderlich.'], 401);
    return $user;
}
