<?php
declare(strict_types=1);

/**
 * Token tests (sprint 8): expiry, logout revocation, rejected formats, and
 * stored hashes only. Uses a temporary database via VC_DATA_DIR.
 */

$tmpDir = sys_get_temp_dir() . '/vc-auth-' . bin2hex(random_bytes(4));
mkdir($tmpDir, 0700, true);
putenv('VC_DATA_DIR=' . $tmpDir);

require_once dirname(__DIR__) . '/lib/schema.php';
require_once dirname(__DIR__) . '/lib/auth.php';

$failures = 0;
$passes = 0;
function check(bool $ok, string $name, int &$failures, int &$passes): void {
    if ($ok) { $passes++; echo "ok   $name\n"; }
    else { $failures++; echo "FAIL $name\n"; }
}

/** Sets the bearer header the way the server would see it. */
function use_token(?string $token): void {
    if ($token === null) unset($_SERVER['HTTP_AUTHORIZATION']);
    else $_SERVER['HTTP_AUTHORIZATION'] = 'Bearer ' . $token;
}

$pdo = vc_init_schema();
$pdo->prepare('INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)')
    ->execute(['alice', 'Alice', password_hash('correct-horse-battery', PASSWORD_DEFAULT), 'operator', time()]);
$userId = (int)$pdo->lastInsertId();

// --- issue and use -----------------------------------------------------------
$token = auth_issue_token($userId, 'test-device');
use_token($token);
check(auth_current_user() !== null, 'a fresh token authenticates', $failures, $passes);

// --- stored form is a hash, never the raw token -----------------------------
$hashes = array_column($pdo->query('SELECT token_hash FROM auth_tokens_secure')->fetchAll(), 'token_hash');
check(in_array(hash('sha256', $token), $hashes, true), 'the database stores the SHA-256 of the token', $failures, $passes);
check(!in_array($token, $hashes, true), 'the raw token is not stored', $failures, $passes);

// --- expiry -------------------------------------------------------------------
$expired = auth_issue_token($userId, 'old-device', -10);
use_token($expired);
check(auth_current_user() === null, 'an expired token is rejected', $failures, $passes);

// --- malformed headers --------------------------------------------------------
foreach (['short', str_repeat('g', 48), str_repeat('a', 47), 'Basic ' . str_repeat('a', 48)] as $bad) {
    $_SERVER['HTTP_AUTHORIZATION'] = str_starts_with($bad, 'Basic') ? $bad : 'Bearer ' . $bad;
    check(auth_current_user() === null, 'malformed header rejected: ' . substr($bad, 0, 12), $failures, $passes);
}

// --- legacy raw tokens are not accepted ---------------------------------------
$legacy = bin2hex(random_bytes(24));
$pdo->exec('CREATE TABLE IF NOT EXISTS auth_tokens (token TEXT PRIMARY KEY, user_id INTEGER)');
$pdo->prepare('INSERT INTO auth_tokens (token, user_id) VALUES (?, ?)')->execute([$legacy, $userId]);
use_token($legacy);
check(auth_current_user() === null, 'a legacy raw token in the old table is not accepted', $failures, $passes);

// --- logout revokes ------------------------------------------------------------
use_token($token);
auth_revoke_token($token);
check(auth_current_user() === null, 'a token is rejected after logout', $failures, $passes);

// --- revoking all tokens of a user (for password changes) ---------------------
$t1 = auth_issue_token($userId, 'phone');
$t2 = auth_issue_token($userId, 'tablet');
$count = auth_revoke_all_for_user($userId);
use_token($t1);
$ok1 = auth_current_user();
use_token($t2);
$ok2 = auth_current_user();
check($count >= 2 && $ok1 === null && $ok2 === null, 'revoking all tokens of a user invalidates every session', $failures, $passes);

$other = (int)$pdo->query("SELECT id FROM users WHERE username = 'alice'")->fetchColumn();
check($other === $userId, 'revocation leaves the user record intact', $failures, $passes);

echo "\n$passes passed, $failures failed\n";

foreach (glob($tmpDir . '/*') ?: [] as $f) @unlink($f);
@rmdir($tmpDir);
exit($failures === 0 ? 0 : 1);
