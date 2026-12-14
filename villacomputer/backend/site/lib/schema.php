<?php
declare(strict_types=1);

require_once __DIR__ . '/auth.php';

/**
 * Initializes authentication tables only. Operational tables and seed telemetry
 * were intentionally removed: no worker/runtime currently provides live data.
 */
function vc_init_schema(): PDO {
    return auth_init();
}
