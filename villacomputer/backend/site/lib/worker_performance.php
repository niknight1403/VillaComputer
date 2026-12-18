<?php
declare(strict_types=1);

require_once __DIR__ . '/compute.php';

/** Observed server-side generic job events, never provider benchmark data. */
function vc_worker_performance(PDO $pdo, int $now): array {
    $q = $pdo->prepare("SELECT w.worker, w.last_seen, w.cpu_count, w.memory_mb,
        m.cpu_pct, m.available_mb, COALESCE(i.paused,0) AS paused,
        COALESCE(a.access,'shared') AS access,
        (SELECT COUNT(*) FROM jobs j WHERE j.worker_id=w.worker
            AND j.state IN ('LEASED','RUNNING','CANCEL_REQUESTED')) AS active_leases,
        COALESCE(e.leased,0) AS leased, COALESCE(e.succeeded,0) AS succeeded,
        COALESCE(e.failed,0) AS failed, COALESCE(e.retry_queued,0) AS retry_queued
        FROM vc_workers w LEFT JOIN vc_worker_metrics m USING(worker)
        LEFT JOIN vc_intake i USING(worker) LEFT JOIN vc_access a USING(worker)
        LEFT JOIN (
            SELECT worker_id,
                SUM(CASE WHEN type='lease' THEN 1 ELSE 0 END) AS leased,
                SUM(CASE WHEN type='finished' AND to_state='SUCCEEDED' THEN 1 ELSE 0 END) AS succeeded,
                SUM(CASE WHEN type='finished' AND to_state='FAILED' THEN 1 ELSE 0 END) AS failed,
                SUM(CASE WHEN type='finished' AND to_state='QUEUED' THEN 1 ELSE 0 END) AS retry_queued
            FROM job_events WHERE created_at>=? AND created_at<=?
            GROUP BY worker_id
        ) e ON e.worker_id=w.worker
        ORDER BY w.last_seen DESC,w.worker LIMIT 100");
    $q->execute([$now-86400,$now]);
    $rows = [];
    foreach ($q->fetchAll() as $row) {
        $fresh = (int)$row['last_seen'] > 0 && (int)$row['last_seen'] >= $now-60 &&
            (int)$row['last_seen'] <= $now;
        $cpu = $fresh && $row['cpu_pct'] !== null ? (int)$row['cpu_pct'] : null;
        $memory = (int)$row['memory_mb'];
        $available = $row['available_mb'] === null ? null : (int)$row['available_mb'];
        $hasMemory = $fresh && $memory > 0 && $available !== null && $available >= 0 && $available <= $memory;
        $ram = null;
        $memoryHigh = false;
        if ($hasMemory) {
            // Compare whole MiB before rounding; 10.001% must not trigger pressure.
            $memoryHigh = $available <= intdiv($memory, 10);
            $rate = 100.0 * $available / $memory;
            $ram = round($rate, 2);
            if (!$memoryHigh && $ram <= 10) $ram = $rate;
        }
        $rows[] = [
            'worker' => $row['worker'], 'access' => $row['access'],
            'last_seen' => (int)$row['last_seen'], 'heartbeat_fresh' => $fresh,
            'paused' => (bool)$row['paused'], 'cpu_pct' => $cpu,
            'host_memory_available_pct' => $ram,
            'reported_pressure' => (($cpu !== null && $cpu >= 90) || $memoryHigh)
                ? 'high' : (($cpu !== null && $ram !== null) ? 'not_triggered' : 'unknown'),
            'active_generic_leases' => (int)$row['active_leases'],
            'events_24h' => ['leases'=>(int)$row['leased'], 'succeeded'=>(int)$row['succeeded'],
                'failed'=>(int)$row['failed'], 'retry_queued'=>(int)$row['retry_queued']],
        ];
    }
    return ['server_time'=>$now, 'window_seconds'=>86400, 'limit'=>100,
        'resource_aware_dispatch'=>getenv('VC_RESOURCE_AWARE_DISPATCH') === '1',
        'workers'=>$rows, 'scope'=>'registered_workers_generic_job_events'];
}
