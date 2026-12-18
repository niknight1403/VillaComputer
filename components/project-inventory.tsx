'use client'

import { type ChangeEvent, useRef, useState } from 'react'
import styles from '@/app/dashboard.module.css'

const maxBytes = 256 * 1024
const systems: Record<string, string> = {
  node: 'Node.js', npm: 'npm', pnpm: 'pnpm', yarn: 'Yarn', bun: 'Bun', python: 'Python', go: 'Go',
  rust: 'Rust', php: 'Composer', gradle: 'Gradle', docker: 'Docker', 'app-json': 'App-Konfiguration',
}

const nodeLockfileManagers = new Set(['npm', 'pnpm', 'yarn', 'bun'])

type Report = {
  files: number
  dirs: number
  truncated: boolean
  detected: string[]
  multipleLockfiles: boolean
  hasReadme: boolean
  hasGitignore: boolean
}
type State =
  | { kind: 'initial' | 'reading' | 'error' }
  | { kind: 'loaded'; report: Report }

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null
}

function count(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function decode(source: string): Report | null {
  const submitted = record(JSON.parse(source))
  const raw = submitted && Object.hasOwn(submitted, 'result')
    ? submitted.kind === 'file_analysis' && submitted.state === 'SUCCEEDED'
      ? record(submitted.result)
      : null
    : submitted
  const project = record(raw?.project)
  if (!raw || !project || !count(raw.files) || !count(raw.dirs) ||
      typeof raw.truncated !== 'boolean' || !Array.isArray(project.detected) ||
      project.detected.length > Object.keys(systems).length || !project.detected.every(v =>
        typeof v === 'string' && Object.hasOwn(systems, v)) ||
      typeof project.multiple_node_lockfiles !== 'boolean' ||
      typeof project.has_readme !== 'boolean' || typeof project.has_gitignore !== 'boolean') return null

  const detected: string[] = project.detected
  if (new Set(detected).size !== detected.length ||
      project.multiple_node_lockfiles !== (detected.filter(key => nodeLockfileManagers.has(key)).length > 1)) return null

  return {
    files: raw.files, dirs: raw.dirs, truncated: raw.truncated,
    detected: detected.map(key => systems[key]),
    multipleLockfiles: project.multiple_node_lockfiles,
    hasReadme: project.has_readme, hasGitignore: project.has_gitignore,
  }
}

export function ProjectInventory() {
  const [state, setState] = useState<State>({ kind: 'initial' })
  const generation = useRef(0)

  async function load(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (!file) return
    const id = ++generation.current
    setState({ kind: 'reading' })
    let report: Report | null = null
    try {
      if (file.size > 0 && file.size <= maxBytes) {
        report = decode(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
      }
    } catch { /* Invalid/undecodable report; no input is echoed or logged. */ }
    if (generation.current === id) setState(report ? { kind: 'loaded', report } : { kind: 'error' })
  }

  const report = state.kind === 'loaded' ? state.report : null
  const headline = state.kind === 'initial' ? 'Noch kein Projektbericht geladen.'
    : state.kind === 'reading' ? 'Projektbericht wird gelesen …'
    : state.kind === 'error' ? 'Projektbericht konnte nicht gelesen werden.'
    : report?.truncated ? 'Unvollständiger Projektbericht.'
    : report?.files === 0 && report.dirs === 0 ? 'Der Bericht enthält keine Dateien oder Ordner.'
    : 'Projektbericht geladen.'

  return (
    <section className={styles.section} id="portfolio" aria-labelledby="portfolio-title">
      <h2 id="portfolio-title">Projektanalyse</h2>
      <div className={styles.inventory}>
        <p className={styles.muted} id="portfolio-help">
          Lade das JSON-Ergebnis einer VillaComputer-Dateianalyse. Die Datei bleibt in diesem Tab.
          Es werden keine GitHub-Projekte verbunden und keine Builds ausgeführt.
        </p>
        <label className={styles.fileLabel} htmlFor="portfolio-file">Projektbericht auswählen</label>
        <input id="portfolio-file" className={styles.fileInput} type="file" accept=".json,application/json"
          aria-describedby="portfolio-help" onChange={load} />
        <p role="status" aria-atomic="true" className={styles.inventoryStatus}>{headline}</p>
        {state.kind === 'error' && <p className={styles.muted}>
          Wähle einen gültigen JSON-Dateianalysebericht bis 256 KiB. Ein früheres Ergebnis wird nicht angezeigt.
        </p>}
        {report && <>
          <div className={styles.inventoryFacts}>
            <p>{report.files} Dateien · {report.dirs} Ordner{report.truncated ? ' (Teilstand)' : ''}</p>
            <p>{report.detected.length ? report.detected.join(' · ') : 'Keine bekannten Build-Dateien erkannt.'}</p>
            <p>README: {report.hasReadme ? 'gefunden' : 'nicht erkannt'} · Gitignore: {report.hasGitignore ? 'gefunden' : 'nicht erkannt'}</p>
            {report.multipleLockfiles && <p>Lockdateien verschiedener Paketmanager erkannt. Prüfe, welcher zum Projekt gehört.</p>}
          </div>
          <button type="button" className={styles.installButton} onClick={() => {
            ++generation.current
            setState({ kind: 'initial' })
          }}>Bericht entfernen</button>
        </>}
      </div>
    </section>
  )
}
