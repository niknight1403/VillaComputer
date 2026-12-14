<?php
declare(strict_types=1);

if (str_starts_with((string)parse_url((string)($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH), '/api/') || isset($_GET['route'])) {
    require_once __DIR__ . '/lib/router.php';
    vc_handle_request();
}
?><!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>VillaComputer API — Status eingeschränkt</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; padding: 2rem; }
  main { max-width: 48rem; margin: 0 auto; }
  section { border: 1px solid #30363d; padding: 1.25rem; margin-block: 1rem; }
  h1 { font-size: 1.5rem; }
  p { color: #8b949e; line-height: 1.6; }
  code { color: #79c0ff; }
  strong { color: #ff7b72; }
</style>
</head>
<body>
<main>
  <section>
    <p><strong>STATUS: DEGRADED</strong></p>
    <h1>VillaComputer Backend</h1>
    <p>Die Steuerungsoberfläche bestätigt derzeit keine verbundenen Compute-Worker, laufenden Jobs oder aktiven KI-Routen. Nicht verifizierte Hardware- und Laufzeitdaten werden nicht angezeigt.</p>
  </section>
  <section>
    <h2>API-Status</h2>
    <p>Der Health-Endpunkt meldet Konfigurationsstatus: <code>GET /api.php?route=/api/v1/health</code>.</p>
    <p>Authentifizierte Produktivaktionen bleiben deaktiviert, bis eine reale Runtime und ein einmaliger Administrator-Bootstrap konfiguriert und geprüft sind.</p>
  </section>
</main>
</body>
</html>
