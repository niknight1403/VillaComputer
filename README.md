# VillaComputer

## Mobile Web-App

`pnpm install --frozen-lockfile`, `pnpm build`, `pnpm start`.

Bei einer HTTPS-Bereitstellung kann die Oberfläche über ein unterstütztes Browsermenü zum Startbildschirm hinzugefügt werden. Manifest, Standalone-Anzeige und PNG-Icons sind integriert. Der Installationsbutton erscheint nur, wenn der Browser einen nativen Installationsdialog anbietet. Kein Offline-Cache und keine native APK; die Oberfläche dokumentiert den Quellcode-Audit, nicht live verbundene Compute-Dienste.

Die GitHub Actions Mobile UI verification prüft den Produktionsbuild, TypeScript, fünf Bildschirmgrößen sowie Manifest und PNG-Icons.
