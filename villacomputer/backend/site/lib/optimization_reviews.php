<?php
declare(strict_types=1);

require_once __DIR__ . '/job_state.php';

/**
 * Durable planning decisions on a completed, read-only optimization report.
 * A decision NEVER authorizes or executes a configuration change.
 * Separate additive table; existing job records and schema version unchanged.
 */
final class OptimizationReviewStore {
    private const RULES = [
        'cpu_pressure' => ['cpu_pct', 90, '>=', 'CPU-Stichprobe hoch. Parallelität nach längerer Messung prüfen.'],
        'memory_pressure' => ['host_memory_available_pct', 10, '<=', 'Wenig verfügbarer Host-RAM. Speicherlimits und gleichzeitige Aufträge prüfen.'],
        'disk_pressure' => ['workspace_disk_free_pct', 10, '<=', 'Wenig freier Platz. Belegung prüfen; nichts automatisch löschen.'],
    ];

    public function __construct(private PDO $pdo) {
        $pdo->exec("CREATE TABLE IF NOT EXISTS optimization_reviews (
            job_id TEXT NOT NULL REFERENCES jobs(id),
            rule TEXT NOT NULL,
            report_hash TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('approved_for_planning', 'rejected')),
            reviewer_user_id INTEGER NOT NULL REFERENCES users(id),
            decided_at INTEGER NOT NULL,
            PRIMARY KEY(job_id, rule)
        )");
    }

    public function preview(string $jobId): array {
        $q = $this->pdo->prepare('SELECT kind, state, result, result_hash FROM jobs WHERE id = ?');
        $q->execute([$jobId]);
        $job = $q->fetch();
        if (!$job || $job['kind'] !== 'optimization_audit' || $job['state'] !== JOB_SUCCEEDED ||
            !is_string($job['result']) || !is_string($job['result_hash']) ||
            !hash_equals($job['result_hash'], hash('sha256', $job['result']))) {
            throw new JobTransitionException('Kein abgeschlossener, unveränderter Optimierungsbericht.');
        }
        $report = json_decode($job['result'], true);
        if (!is_array($report) || ($report['report_kind'] ?? null) !== 'optimization_audit' ||
            ($report['mode'] ?? null) !== 'read_only' || ($report['changes_applied'] ?? null) !== [] ||
            !is_int($report['measured_at'] ?? null) || !is_array($report['metrics'] ?? null) ||
            !is_array($report['evaluations'] ?? null)) {
            throw new JobTransitionException('Ungültiger Optimierungsbericht.');
        }
        $proposals = [];
        foreach ($report['evaluations'] as $entry) {
            if (!is_array($entry)) continue;
            $rule = $entry['rule'] ?? null;
            if (!is_string($rule) || !isset(self::RULES[$rule]) ||
                ($entry['status'] ?? null) !== 'review_required') continue;
            [$metric, $threshold, $comparison, $proposal] = self::RULES[$rule];
            $value = $report['metrics'][$metric] ?? null;
            if ((!is_int($value) && !is_float($value)) || !is_finite((float)$value) ||
                $value < 0 || $value > 100 || ($entry['value'] ?? null) != $value ||
                ($entry['metric'] ?? null) !== $metric ||
                ($comparison === '>=' ? $value < $threshold : $value > $threshold)) continue;
            $proposals[$rule] = [
                'rule' => $rule, 'metric' => $metric, 'measured_value' => $value,
                'threshold' => $threshold, 'comparison' => $comparison, 'proposal' => $proposal,
                'decision' => 'pending', 'execution_allowed' => false,
            ];
        }
        $q = $this->pdo->prepare('SELECT rule, report_hash, decision, reviewer_user_id, decided_at
                                   FROM optimization_reviews WHERE job_id = ? ORDER BY rule');
        $q->execute([$jobId]);
        foreach ($q->fetchAll() as $row) {
            if (isset($proposals[$row['rule']]) && hash_equals($job['result_hash'], $row['report_hash'])) {
                $proposals[$row['rule']]['decision'] = $row['decision'];
                $proposals[$row['rule']]['reviewer_user_id'] = (int)$row['reviewer_user_id'];
                $proposals[$row['rule']]['decided_at'] = (int)$row['decided_at'];
            }
        }
        return [
            'job_id' => $jobId, 'report_hash' => $job['result_hash'],
            'measured_at' => $report['measured_at'], 'mode' => 'planning_only',
            'execution_allowed' => false, 'proposals' => array_values($proposals),
        ];
    }

    public function decide(string $jobId, string $rule, string $decision, string $hash, int $userId, int $now): void {
        if (!isset(self::RULES[$rule]) || !in_array($decision, ['approved_for_planning', 'rejected'], true)) {
            throw new JobTransitionException('Unzulässige Entscheidung.');
        }
        $this->pdo->exec('BEGIN IMMEDIATE');
        try {
            $preview = $this->preview($jobId);
            if (!hash_equals($preview['report_hash'], $hash)) {
                throw new JobTransitionException('Bericht geändert. Vorschau erneut laden.');
            }
            $selected = null;
            foreach ($preview['proposals'] as $proposal) {
                if ($proposal['rule'] === $rule) $selected = $proposal;
            }
            if ($selected === null) throw new JobTransitionException('Kein überprüfbarer Vorschlag für diese Regel.');
            if ($selected['decision'] !== 'pending') {
                if ($selected['decision'] !== $decision || $selected['reviewer_user_id'] !== $userId) {
                    throw new JobTransitionException('Entscheidung bereits dokumentiert.');
                }
                $this->pdo->exec('COMMIT');
                return; // identical retry; original reviewer/time preserved
            }
            $this->pdo->prepare('INSERT INTO optimization_reviews
                (job_id, rule, report_hash, decision, reviewer_user_id, decided_at) VALUES (?, ?, ?, ?, ?, ?)')
                ->execute([$jobId, $rule, $hash, $decision, $userId, $now]);
            $this->pdo->exec('COMMIT');
        } catch (Throwable $e) {
            $this->pdo->exec('ROLLBACK');
            throw $e;
        }
    }
}
