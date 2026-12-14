<?php
declare(strict_types=1);

require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/job_state.php';

/**
 * Initializes authentication and job tables. Seed telemetry was intentionally
 * removed: no worker/runtime currently provides live data, so the job tables
 * start empty.
 */
function vc_init_schema(): PDO {
    $pdo = auth_init();
    new JobStore($pdo); // creates the jobs and job_events tables if missing
    return $pdo;
}
