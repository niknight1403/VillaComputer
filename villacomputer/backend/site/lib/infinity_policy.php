<?php
declare(strict_types=1);

// Only the new development jobs are governed here. Existing worker kinds and
// their separate intake controls retain their existing contract.
function vc_infinity_kind(string $kind): bool {
    return in_array($kind, ['tool_forge_audit','mesh_inference','sandbox_run'], true);
}
function vc_infinity_project(mixed $value): bool {
    if (!is_string($value) || strlen($value) > 160) return false;
    if ($value === '.') return true;
    return (bool)preg_match('#\A[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}){0,7}\z#D', $value);
}
// Best-effort credential pattern screen before the prompt reaches SQLite.
// This is not a complete DLP scanner; private credentials must never be submitted.
function vc_infinity_credential_text(string $text): bool {
    return preg_match('#-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\bBearer\s+[A-Za-z0-9._~+/=-]{12,}|\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,})\b|[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|\b[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*\S{6,}#i', $text) !== 0;
}
function vc_infinity_mesh_task(mixed $task): bool {
    return is_array($task) && !array_is_list($task)
        && array_diff(array_keys($task), ['capability','prompt','max_output_tokens']) === []
        && in_array($task['capability'] ?? null, ['chat','code','review','summarize'], true)
        && is_string($task['prompt'] ?? null) && strlen($task['prompt']) >= 1 && strlen($task['prompt']) <= 4096
        && !vc_infinity_credential_text($task['prompt'])
        && (!array_key_exists('max_output_tokens', $task) || (is_int($task['max_output_tokens'])
            && $task['max_output_tokens'] >= 1 && $task['max_output_tokens'] <= 512));
}
function vc_infinity_payload_valid(string $kind, array $payload, int $attempts): bool {
    if (!vc_infinity_kind($kind)) return true;
    if ($attempts !== 1) return false;
    if ($kind === 'tool_forge_audit') {
        return array_diff(array_keys($payload), ['project']) === [] && vc_infinity_project($payload['project'] ?? '.');
    }
    if ($kind === 'sandbox_run') {
        return array_diff(array_keys($payload), ['profile','project']) === []
            && in_array($payload['profile'] ?? null, ['python-unittest','python-syntax'], true)
            && vc_infinity_project($payload['project'] ?? '.');
    }
    if (($payload['mode'] ?? null) === 'cascade') {
        unset($payload['mode']);
        return vc_infinity_mesh_task($payload);
    }
    $tasks = $payload['tasks'] ?? null;
    return ($payload['mode'] ?? null) === 'fan_out' && array_diff(array_keys($payload), ['mode','tasks']) === []
        && is_array($tasks) && array_is_list($tasks) && count($tasks) >= 1 && count($tasks) <= 4
        && count(array_filter($tasks, 'vc_infinity_mesh_task')) === count($tasks);
}
function vc_infinity_schema(PDO $pdo): void {
    $pdo->exec('CREATE TABLE IF NOT EXISTS infinity_intake_events (
        revision INTEGER PRIMARY KEY AUTOINCREMENT, paused INTEGER NOT NULL CHECK(paused IN (0,1)),
        actor_id INTEGER NOT NULL, created_at INTEGER NOT NULL)');
}
function vc_infinity_policy(PDO $pdo): array {
    $row = $pdo->query('SELECT revision,paused,created_at FROM infinity_intake_events ORDER BY revision DESC LIMIT 1')->fetch(PDO::FETCH_ASSOC);
    return ['scope'=>'infinity_new_job_intake','revision'=>$row ? (int)$row['revision'] : 0,
        'paused'=>$row ? (bool)$row['paused'] : false,'updated_at'=>$row ? (int)$row['created_at'] : null,
        'running_jobs_stopped'=>false];
}
function vc_infinity_set_policy(PDO $pdo, bool $paused, int $revision, int $actor, int $now): array {
    $pdo->exec('BEGIN IMMEDIATE');
    try {
        $current = vc_infinity_policy($pdo);
        if ($current['revision'] !== $revision) throw new JobTransitionException('Infinity policy revision changed');
        if ($current['paused'] !== $paused) {
            $pdo->prepare('INSERT INTO infinity_intake_events (paused,actor_id,created_at) VALUES (?,?,?)')->execute([(int)$paused,$actor,$now]);
        }
        $result=vc_infinity_policy($pdo);
        $pdo->exec('COMMIT');
        return $result;
    } catch (Throwable $e) { $pdo->exec('ROLLBACK'); throw $e; }
}
