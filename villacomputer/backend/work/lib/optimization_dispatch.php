<?php
declare(strict_types=1);

require_once __DIR__ . '/optimization_reviews.php';

/**
 * One deliberately narrow, global scheduler policy. Never executes shell,
 * changes OS settings, interrupts existing work or enables paid inference.
 * Apply/rollback are separate explicit administrator actions.
 */
final class OptimizationDispatchPolicy {
    public function __construct(private PDO $pdo) {}

    public function view(): array {
        $last = $this->pdo->query('SELECT * FROM optimization_dispatch_history ORDER BY revision DESC LIMIT 1')->fetch();
        $active = (int)$this->pdo->query("SELECT COUNT(*) FROM jobs WHERE kind='file_analysis'
            AND state IN ('LEASED','RUNNING','CANCEL_REQUESTED')")->fetchColumn();
        $history = $this->pdo->query('SELECT * FROM optimization_dispatch_history ORDER BY revision DESC LIMIT 50')->fetchAll();
        return [
            'scope' => 'global_file_analysis_dispatch',
            'revision' => $last ? (int)$last['revision'] : 0,
            'limit' => !$last || $last['new_limit'] === null ? null : (int)$last['new_limit'],
            'active_leases' => $active,
            'rollback_available' => (bool)($last && $last['action'] === 'apply'),
            'history' => $history,
        ];
    }

    /** The only supported application: restrict new file-analysis leases to one. */
    public function apply(string $jobId, string $rule, string $hash, int $revision, int $actor, int $now): array {
        if (!in_array($rule, ['cpu_pressure','memory_pressure'], true)) {
            throw new JobTransitionException('Für diese Regel existiert keine ausführbare Maßnahme.');
        }
        // Initialize the additive review table outside the transaction.
        $reviews = new OptimizationReviewStore($this->pdo);
        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            $current = $this->view();
            if ($current['revision'] !== $revision || $current['limit'] !== null) {
                throw new JobTransitionException('Richtlinie geändert oder bereits aktiv.');
            }
            $report = $reviews->preview($jobId);
            if (!hash_equals($report['report_hash'], $hash) ||
                $report['measured_at'] > $now || $report['measured_at'] < $now - 900) {
                throw new JobTransitionException('Bericht veraltet oder geändert; neue Messung erforderlich.');
            }
            $approved = false;
            foreach ($report['proposals'] as $p) {
                if ($p['rule'] === $rule && $p['decision'] === 'approved_for_planning') $approved = true;
            }
            if (!$approved) throw new JobTransitionException('Keine passende Planungsfreigabe.');
            $this->pdo->prepare("INSERT INTO optimization_dispatch_history
                (action, previous_limit, new_limit, source_job_id, report_hash, rule, actor_user_id, changed_at)
                VALUES ('apply', NULL, 1, ?, ?, ?, ?, ?)")
                ->execute([$jobId, $hash, $rule, $actor, $now]);
            $result = $this->view();
            $this->pdo->exec('COMMIT');
            return $result;
        } catch (Throwable $e) {
            $this->pdo->exec('ROLLBACK');
            throw $e;
        }
    }

    public function rollback(int $revision, int $actor, int $now): array {
        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            $current = $this->view();
            if ($current['revision'] !== $revision || !$current['rollback_available']) {
                throw new JobTransitionException('Keine passende aktive Richtlinie zum Rückgängigmachen.');
            }
            $last = $current['history'][0];
            $this->pdo->prepare("INSERT INTO optimization_dispatch_history
                (action, previous_limit, new_limit, source_job_id, report_hash, rule, actor_user_id, changed_at)
                VALUES ('rollback', ?, ?, ?, ?, ?, ?, ?)")
                ->execute([$last['new_limit'], $last['previous_limit'], $last['source_job_id'],
                    $last['report_hash'], $last['rule'], $actor, $now]);
            $result = $this->view();
            $this->pdo->exec('COMMIT');
            return $result;
        } catch (Throwable $e) {
            $this->pdo->exec('ROLLBACK');
            throw $e;
        }
    }
}
