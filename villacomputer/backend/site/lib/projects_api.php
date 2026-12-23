<?php
declare(strict_types=1);

require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/job_state.php';

function vc_projects_schema(PDO $pdo): void {
    $pdo->exec('CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY,
        owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        framework TEXT NOT NULL,
        source_revision TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )');
    $pdo->exec('CREATE INDEX IF NOT EXISTS projects_owner_updated ON projects(owner_user_id, updated_at DESC)');
}

function vc_project_public(array $row): array {
    return [
        'id' => (string)$row['id'],
        'name' => (string)$row['name'],
        'framework' => (string)$row['framework'],
        'source_revision' => $row['source_revision'] === null ? null : (string)$row['source_revision'],
        'created_at' => (int)$row['created_at'],
        'updated_at' => (int)$row['updated_at'],
        'build_capability' => 'NOT_CONFIGURED',
    ];
}

/** Handle the authenticated user project registry. */
function vc_projects_api(PDO $pdo, string $path, string $method): void {
    if (!str_starts_with($path, '/api/v1/projects')) return;
    if (!in_array($method, ['GET', 'POST', 'DELETE'], true)) {
        json_out(['ok' => false, 'error' => 'Methode nicht erlaubt.'], 405);
    }
    $user = auth_require_user();
    vc_projects_schema($pdo);
    $uid = (int)$user['id'];

    if ($path === '/api/v1/projects' && $method === 'GET') {
        $stmt = $pdo->prepare('SELECT * FROM projects WHERE owner_user_id = ? ORDER BY updated_at DESC LIMIT 100');
        $stmt->execute([$uid]);
        json_out(['ok' => true, 'projects' => array_map('vc_project_public', $stmt->fetchAll())]);
    }

    if ($path === '/api/v1/projects' && $method === 'POST') {
        $input = json_in();
        if (array_diff(array_keys($input), ['name', 'framework']) !== []) {
            json_out(['ok' => false, 'error' => 'Nur name und framework werden akzeptiert.'], 422);
        }
        $name = trim((string)($input['name'] ?? ''));
        $framework = $input['framework'] ?? null;
        if ($name === '' || strlen($name) > 100 || preg_match('/[\\x00-\\x1f\\x7f]/', $name)
            || !is_string($framework) || !in_array($framework, ['web-node', 'android-gradle'], true)) {
            json_out(['ok' => false, 'error' => 'Projektname oder freigegebenes Framework-Profil ist ungültig.'], 422);
        }
        $id = bin2hex(random_bytes(16));
        $now = time();
        $stmt = $pdo->prepare('INSERT INTO projects (id, owner_user_id, name, framework, source_revision, created_at, updated_at) VALUES (?, ?, ?, ?, NULL, ?, ?)');
        $stmt->execute([$id, $uid, $name, $framework, $now, $now]);
        $stmt = $pdo->prepare('SELECT * FROM projects WHERE id = ?');
        $stmt->execute([$id]);
        json_out(['ok' => true, 'project' => vc_project_public($stmt->fetch())], 201);
    }

    if (preg_match('#^/api/v1/projects/([a-f0-9]{32})$#D', $path, $match) && $method === 'DELETE') {
        $stmt = $pdo->prepare('DELETE FROM projects WHERE id = ? AND owner_user_id = ?');
        $stmt->execute([$match[1], $uid]);
        if ($stmt->rowCount() === 0) json_out(['ok' => false, 'error' => 'Projekt nicht gefunden.'], 404);
        json_out(['ok' => true, 'deleted' => true]);
    }

    if (preg_match('#^/api/v1/projects/([a-f0-9]{32})/builds$#D', $path, $match) && $method === 'POST') {
        $stmt = $pdo->prepare('SELECT id FROM projects WHERE id = ? AND owner_user_id = ?');
        $stmt->execute([$match[1], $uid]);
        if (!$stmt->fetchColumn()) json_out(['ok' => false, 'error' => 'Projekt nicht gefunden.'], 404);
        json_out([
            'ok' => false,
            'error' => 'BUILD_RUNNER_NOT_CONFIGURED: Kurzlebige GitHub-Actions-Runner und OIDC-gestützter Projektzugriff sind noch nicht eingerichtet.',
            'supported_profiles' => ['web-node', 'android-gradle'],
        ], 503);
    }

    json_out(['ok' => false, 'error' => 'API-Route nicht gefunden.'], 404);
}
