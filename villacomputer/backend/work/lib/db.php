<?php
declare(strict_types=1);

/**
 * Reusable SQLite3 + JSON API helper for OonaBuilder websites & mobile app backends.
 * Keeps database files under ./data/app.db with restrictive filesystem permissions.
 */

function cors_json_headers(): void {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store, no-cache, must-revalidate');
    header('Vary: Origin');
    $origin = (string)($_SERVER['HTTP_ORIGIN'] ?? '');
    $allowedOrigin = trim((string)(getenv('VC_CORS_ORIGIN') ?: ''));
    if ($origin !== '' && $allowedOrigin !== '' && hash_equals($allowedOrigin, $origin)) {
        header('Access-Control-Allow-Origin: ' . $allowedOrigin);
    }
    header('Access-Control-Allow-Methods: GET, POST, DELETE, OPTIONS');
    header('Access-Control-Allow-Headers: Content-Type, Authorization, X-VC-Bootstrap-Token');
    if (($_SERVER['REQUEST_METHOD'] ?? '') === 'OPTIONS') {
        http_response_code(204);
        exit;
    }
}

function json_in(): array {
    $raw = file_get_contents('php://input');
    if (!$raw) return $_POST ?: [];
    $decoded = json_decode($raw, true);
    return is_array($decoded) ? $decoded : [];
}

function json_out(array $payload, int $status = 200): never {
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function db(?string $filename = null): PDO {
    static $pool = [];
    $name = $filename ?: 'app.db';
    if (isset($pool[$name])) return $pool[$name];
    // VC_DATA_DIR lets tests use a temporary database; production uses ./data.
    $dir = rtrim((string)(getenv('VC_DATA_DIR') ?: dirname(__DIR__) . '/data'), '/');
    if (!is_dir($dir)) {
        @mkdir($dir, 0700, true);
    }
    @chmod($dir, 0700);
    $dbPath = $dir . '/' . basename($name);
    $pdo = new PDO('sqlite:' . $dbPath, null, null, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
    ]);
    $pdo->exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;');
    @chmod($dbPath, 0600);
    return $pool[$name] = $pdo;
}
