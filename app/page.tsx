import styles from './dashboard.module.css'
import { InstallApp } from '@/components/install-app'

const controls = [
  { name: 'Compute-Worker', value: '0 verifiziert', status: 'Blockiert' },
  { name: 'Live-LLM-Routen', value: '0 konfiguriert', status: 'Nicht eingerichtet' },
  { name: 'Persistente Jobs', value: 'Nicht verfügbar', status: 'Im Backup simuliert' },
  { name: 'Produktionsfreigabe', value: 'Gesperrt', status: 'Blockiert' },
]

const findings = [
  { title: 'Demo-Administrator', detail: 'Das Backup erstellte einen fest codierten Demo-Admin. Der Android-Client versuchte nach HTTP 401 automatisch erneut den Demo-Login.', label: 'Kritisch' },
  { title: 'Simulierter Betriebszustand', detail: 'Seed-Daten und API-Aktionen meldeten GPU-Telemetrie, Jobs, Checkpoints, Runner-Tokens und LLM-Routing ohne reale Worker oder Anbieter.', label: 'Kritisch' },
  { title: 'Produktionsdaten nicht abgesichert nachgewiesen', detail: 'Die Nginx-Vorlage belegt keine tatsächlich wirksamen Produktionsregeln zum Schutz von SQLite- und Backup-Dateien.', label: 'Blockiert' },
]

const navigation = [
  { href: '#overview', label: 'Übersicht', path: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z' },
  { href: '#services', label: 'Dienste', path: 'M4 4h16v6H4z M4 14h16v6H4z M7 7h1 M7 17h1' },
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
            <div><div className={styles.name}>VillaComputer</div><div className={styles.muted}>Engineering Control Plane</div></div>
          </div>
          <span className={styles.badge}>Auditmodus</span>
        </header>
        <section className={styles.hero} aria-labelledby="dashboard-title">
          <div className={styles.heroCopy}>
            <div className={styles.eyebrow}>Quantum Compute · Infinity</div>
            <h1 id="dashboard-title">Dein Compute Control Center</h1>
            <p>Quellcode-Audit, keine Live-Verbindung. Nicht verifizierte Dienste werden als blockiert oder nicht konfiguriert ausgewiesen. Keine simulierten Hardware- oder Inferenzergebnisse.</p>
          </div>
          <div className={styles.orbit} aria-hidden="true">
            <div className={styles.ring} /><div className={styles.ring} /><div className={styles.ring} />
            <div className={styles.core}>AUDIT<br />OFFLINE</div>
          </div>
        </section>
        <section className={styles.section} id="services" aria-labelledby="service-title">
          <h2 id="service-title">Dienststatus laut Quellcode-Audit</h2>
          <div className={styles.cards}>
            {controls.map(control => (
              <article key={control.name} className={styles.card}>
                <h3 className={styles.muted}>{control.name}</h3>
                <div className={styles.metric}>{control.value}</div>
                <span className={styles.badge}>{control.status}</span>
              </article>
            ))}
          </div>
        </section>
        <section className={styles.section} id="release" aria-labelledby="release-title">
          <div className={styles.gate}>
            <div className={styles.gateTop}><h2 id="release-title">Release-Gate</h2><span className={styles.badge}>Blockiert</span></div>
            <p className={styles.muted}>Das Archiv enthält Android 1.0 (versionCode 1). Eine Freigabe für 2.0 setzt verifizierte Authentifizierung, reale Laufzeitdaten, Worker-Integration, Deployment-Schutz und bestandene Tests voraus.</p>
          </div>
        </section>
        <section className={styles.section} id="audit" aria-labelledby="audit-title">
          <h2 id="audit-title">Priorisierte Audit-Befunde</h2>
          <div className={styles.findings}>
            {findings.map(finding => (
              <article className={styles.finding} key={finding.title}>
                <span className={styles.badge}>{finding.label}</span>
                <h3>{finding.title}</h3>
                <p className={styles.muted}>{finding.detail}</p>
              </article>
            ))}
          </div>
        </section>
        <InstallApp />
        <footer className={styles.footer}><p className={styles.muted}>Quelle: VillaComputer-Backup.zip · 14.12.2026. Deployment, externe Zugangsdaten und Live-Worker wurden nicht geprüft.</p></footer>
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
