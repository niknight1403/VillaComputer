<?php
declare(strict_types=1);

require_once __DIR__ . '/../lib/router.php';

$pdo = new PDO('sqlite::memory:', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$store = new JobStore($pdo);
for ($i = 0; $i < 101; ++$i) {
    $store->create(sprintf('own-%03d', $i), 2, 1000, 7);
}
$store->create('other', 2, 1001, 8);
$store->create('unowned', 2, 1002);

$own = vc_build_state($pdo, ['id' => 7, 'role' => 'user']);
$admin = vc_build_state($pdo, ['id' => 9, 'role' => 'admin']);
if (count($own['jobs']) !== 100 || $own['jobs'][0]['id'] !== 'own-100'
    || $own['summary']['jobs_queued'] !== 101 || $admin['summary']['jobs_queued'] !== 103
    || vc_build_state($pdo)['summary']['jobs_queued'] !== 0) {
    throw new RuntimeException('Dashboard must count all visible jobs independently of the page limit.');
}
$row = $store->listVisible(7, false, 1)[0];
if (array_intersect(['payload', 'result', 'worker_id'], array_keys($row))) {
    throw new RuntimeException('Dashboard list fetched private detail columns.');
}
echo "Dashboard paging and visibility OK\n";
