import styles from './dashboard.module.css'
import { InstallApp } from '@/components/install-app'
import { ProjectInventory } from '@/components/project-inventory'
import { InfinityControl } from '@/components/infinity-control'

import audit from '@/RELEASE_GATE.json'

const checks: Record<string, string> = {
  'backend-runtime-tests': 'Backend-Tests',
  'worker-tests': 'Worker-Tests',
  'backend-source-parity': 'Abgleich der Backend-Dateien',
  'android-build': 'Android-Build',
  'android-tests': 'Android-Tests',
  'web-audit-typecheck': 'Web-Typprüfung',
  'web-production-build': 'Web-Build',
  'web-audit-preview': 'Mobile Browseransicht',
  'security-audit': 'Sicherheitsprüfung',
  'database-backup-restore': 'Datensicherung und Wiederherstellung',
  'live-worker-acceptance': 'Worker über HTTPS',
  'live-llm-inference': 'KI-Anfrage beim Anbieter',
  'production-hosting-verification': 'Produktionsserver',
  'signed-release-artifact': 'Produktionssignatur',
  'ci-verification-of-this-change': 'Automatisierte Integrationstests',
}
const labels: Record<string, string> = {
  VERIFIED: 'Bestätigt', BLOCKED: 'Blockiert', PARTIAL: 'Teilweise geprüft', NOT_RUN: 'Ausstehend',
}
const verified = audit.gates.filter(check => check.status === 'VERIFIED')
const pending = audit.gates.filter(check => check.status !== 'VERIFIED')
const released = audit.releaseAllowed && pending.length === 0
const controls = [
  ['production-hosting-verification', 'Hosting'],
  ['live-worker-acceptance', 'Worker'],
  ['live-llm-inference', 'KI-Anfrage'],
  ['signed-release-artifact', 'Signatur'],
]
const repo = 'https://github.com/niknight1403/VillaComputer'

const navigation = [
  { href: '#overview', label: 'Übersicht', path: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z' },
  { href: '#services', label: 'Dienste', path: 'M4 4h16v6H4z M4 14h16v6H4z M7 7h1 M7 17h1' },
  { href: '#portfolio', label: 'Projekte', path: 'M3 7h7l2 2h9v10H3z M3 7V5h7l2 2h9v2' },
  { href: '#audit', label: 'Audit', path: 'M12 3 21 7v5c0 5-9 9-9 9s-9-4-9-9V7z M12 8v5 M12 16h.01' },
  { href: '#release', label: 'Release', path: 'M5 8h14v12H5z M3 4h18v4H3z M10 12h4' },
]

export default function Page() {
  return (
    <div className={styles.shell}>
      <main className={styles.content} id="overview">
        <header className={styles.header}>
          <div className={styles.brand}>
            <span className={styles.logo} aria-hidden="true">VC</span>
            <div><div className={styles.name}>VillaComputer</div><div className={styles.muted}>Technischer Prüfbericht</div></div>
          </div>
          <span className={styles.badge}>Auditmodus</span>
        </header>
        <section className={styles.hero} aria-labelledby="dashboard-title">
          <div className={styles.heroCopy}>
            <div className={styles.eyebrow}>Android · Beta</div>
            <h1 id="dashboard-title">Dein Compute Control Center</h1>
            <p>Prüfstand vom <time dateTime={audit.auditedAt}>{audit.auditedAt.split('-').reverse().join('.')}</time> · Statischer Bericht, Live-Zugriff separat</p>
            <a className={styles.jump} href="#audit">{pending.length} offene Prüfungen ansehen ↓</a>
            <a className={styles.jump} href="#development">Live Development Center öffnen ↓</a>
          </div>
          <div className={styles.orbit} aria-hidden="true">
            <div className={styles.ring} /><div className={styles.ring} /><div className={styles.ring} />
            <div className={styles.core}>{verified.length} / {audit.gates.length}<br />BESTÄTIGT</div>
          </div>
        </section>
        <section className={styles.section} id="services" aria-labelledby="service-title">
          <h2 id="service-title">Dienststatus laut Quellcode-Audit</h2>
          <div className={styles.cards}>
            {controls.map(([id, name]) => {
              const status = audit.gates.find(gate => gate.id === id)?.status ?? ''
              return (
                <article key={id} className={styles.card}>
                  <h3 className={styles.metric}>{name}</h3>
                  <span className={styles.badge} data-status={status}>{labels[status] ?? 'Unbekannt'}</span>
                </article>
              )
            })}
          </div>
        </section>
        <ProjectInventory />
        <InfinityControl />
        <section className={styles.section} id="release" aria-labelledby="release-title">
          <div className={styles.gate}>
            <div className={styles.gateTop}><h2 id="release-title">Produktionsfreigabe</h2><span className={styles.badge} data-status={released ? 'VERIFIED' : 'BLOCKED'}>{released ? 'Freigegeben' : 'Blockiert'}</span></div>
            <p className={styles.muted}>Die Android-Beta ist für Testdaten vorgesehen. Die Freigabe für den Produktivbetrieb wird separat geprüft.</p>
            <a className={styles.jump} href={repo + '/releases'}>Versionen auf GitHub ↗</a>
          </div>
        </section>
        <section className={styles.section} id="audit" aria-labelledby="audit-title">
          <h2 id="audit-title">Prüfbericht · {verified.length} von {audit.gates.length} bestätigt</h2>
          <progress className={styles.progress} aria-label="Bestätigte Prüfungen" value={verified.length} max={audit.gates.length} />
          {[pending, verified].map((group, index) => (
            <details key={index} className={styles.group} open={index === 0}>
              <summary>{index === 0 ? 'Offen' : 'Bestätigt'} ({group.length})</summary>
              <ul>
                {group.map(check => (
                  <li key={check.id}>
                    {checks[check.id] ?? check.id}
                    <span className={styles.badge} data-status={check.status}>{labels[check.status] ?? 'Unbekannt'}</span>
                  </li>
                ))}
              </ul>
            </details>
          ))}
          <a className={styles.jump} href={repo + '/actions/runs/49327915118'}>Früherer Server · HTTP 503 am 14.12.2026 ↗</a>
        </section>
        <InstallApp />
        <footer className={styles.footer}><p className={styles.muted}>Quelle RELEASE_GATE.json · Geprüfter Commit {audit.auditedCommit.slice(0, 7)}. Der Bericht bildet den damaligen Stand ab.</p></footer>
      </main>
      <nav className={styles.nav} aria-label="Dashboard-Navigation">
        {navigation.map(item => (
          <a key={item.href} href={item.href}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={item.path} /></svg>
            {item.label}
          </a>
        ))}
      </nav>
    </div>
  )
}
