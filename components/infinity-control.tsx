'use client'

import { type FormEvent, useEffect, useRef, useState } from 'react'
import styles from './infinity-control.module.css'

const policyPath = '/api/v1/jobs/infinity-policy'
const jobPath = '/api/v1/jobs'
const planPath = '/api/v1/jobs/infinity-plans'
const workerIdPattern = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/
const maxBytes = 256 * 1024
const jobIdPattern = /^[A-Za-z0-9_-]{1,64}$/
const toolIdPattern = /^[a-z][a-z0-9_-]{0,40}$/
const states: Record<string, string> = {
  QUEUED: 'Wartend', LEASED: 'Zugewiesen', RUNNING: 'Läuft', FAILED: 'Fehler',
  CANCEL_REQUESTED: 'Abbruch angefordert', CANCELLED: 'Abgebrochen', SUCCEEDED: 'Abgeschlossen',
}
const planStates: Record<string,string> = {...states, WAITING_DEPENDENCY:'Wartet auf vorherige Aufgabe', BLOCKED:'Durch fehlgeschlagene Voraussetzung blockiert'}
const kinds = new Set(['tool_forge_audit', 'mesh_inference', 'sandbox_run'])
const toolStates = new Set(['READY', 'MISSING', 'QUARANTINED', 'UNVERIFIED', 'FAILED', 'TIMEOUT'])
const healthStates = new Set(['NOT_RUN', 'VERSION_OK', 'VERSION_UNPARSED', 'FAILED', 'TIMEOUT', 'BUDGET_EXHAUSTED'])
const installStates = new Set(['UNVERIFIED', 'NOT_REQUIRED', 'BLOCKED_APPROVAL', 'BLOCKED_TRUST', 'BLOCKED_VERSION'])

type Connection = { origin: string; token: string }
type Policy = { paused: boolean; revision: number }
type Job = { id: string; kind: string; state: string; attempts: number; maxAttempts: number }
type Tool = { id: string; required: boolean; status: string; version: string | null; provenance: string | null; health: string; install: string; capabilities: string[] }
type Report = { stacks: string[]; tools: Tool[]; truncated: boolean }
type Detail = { job: Job; report: Report | null }
type PlanTask = { step: number; jobId: string; state: string; jobState: string; attempts: number; resultHash: string | null }
type Plan = { id: string; project: string; worker: string; paused: boolean; globalPaused: boolean; revision: number; createdAt: number; allSucceeded: boolean; tasks: PlanTask[] }

function object(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}
function nonnegative(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}
function safeLabels(value: unknown, limit: number): value is string[] {
  return Array.isArray(value) && value.length <= limit && value.every(v => typeof v === 'string' && toolIdPattern.test(v))
}
function parsePolicy(value: unknown): Policy {
  const raw = object(object(value)?.policy)
  if (!raw || raw.scope !== 'infinity_new_job_intake' || typeof raw.paused !== 'boolean' || !nonnegative(raw.revision) || raw.running_jobs_stopped !== false) throw new Error('schema')
  return { paused: raw.paused, revision: raw.revision }
}
function parseJob(value: unknown): Job {
  const raw = object(value)
  if (!raw || typeof raw.id !== 'string' || !jobIdPattern.test(raw.id) || typeof raw.kind !== 'string' || !kinds.has(raw.kind) ||
    typeof raw.state !== 'string' || !Object.hasOwn(states, raw.state) || !nonnegative(raw.attempts) || !nonnegative(raw.max_attempts) ||
    raw.max_attempts > 10 || raw.attempts > raw.max_attempts) throw new Error('schema')
  return { id: raw.id, kind: raw.kind, state: raw.state, attempts: raw.attempts, maxAttempts: raw.max_attempts }
}
function parseJobs(value: unknown): Job[] {
  const list = object(value)?.jobs
  if (!Array.isArray(list) || list.length > 100) throw new Error('schema')
  const jobs = list.filter(j => {const raw = object(j); return raw && typeof raw.kind === 'string' && kinds.has(raw.kind)}).map(parseJob)
  if (new Set(jobs.map(j => j.id)).size !== jobs.length) throw new Error('schema')
  return jobs
}
function hasFields(raw: Record<string, unknown>, fields: string[]) {
  return Object.keys(raw).length === fields.length && fields.every(field => Object.hasOwn(raw,field))
}
function parsePlan(value: unknown): Plan {
  const raw = object(value)
  if (!raw || !hasFields(raw,['id','project','target_worker','mode','paused','revision','created_at','global_intake_paused','running_jobs_stopped','tasks','all_tasks_succeeded','release_ready']) || typeof raw.id !== 'string' || !jobIdPattern.test(raw.id) || typeof raw.project !== 'string' || !validProject(raw.project) ||
      typeof raw.target_worker !== 'string' || !workerIdPattern.test(raw.target_worker) || raw.mode !== 'fixed_local_audit' ||
      typeof raw.paused !== 'boolean' || typeof raw.global_intake_paused !== 'boolean' || !nonnegative(raw.revision) ||
      !nonnegative(raw.created_at) || raw.running_jobs_stopped !== false || raw.release_ready !== false ||
      typeof raw.all_tasks_succeeded !== 'boolean' || !Array.isArray(raw.tasks) || raw.tasks.length !== 2) throw new Error('schema')
  const tasks: PlanTask[] = raw.tasks.map((value, index) => {
    const t = object(value)
    if (!t || !hasFields(t,['step','job_id','role','depends_on','state','job_state','attempts','result_hash']) || t.step !== index+1 || typeof t.job_id !== 'string' || !jobIdPattern.test(t.job_id) ||
        t.role !== (index === 0 ? 'Tool Hunter' : 'Quality Supervisor') ||
        typeof t.state !== 'string' || !Object.hasOwn(planStates,t.state) ||
        typeof t.job_state !== 'string' || !Object.hasOwn(states,t.job_state) ||
        !nonnegative(t.attempts) || t.attempts > 1 || !Array.isArray(t.depends_on) ||
        (index === 0 ? t.depends_on.length !== 0 : t.depends_on.length !== 1 || t.depends_on[0] !== 1) ||
        (t.result_hash !== null && (typeof t.result_hash !== 'string' || !/^[a-f0-9]{64}$/.test(t.result_hash))) ||
        ((t.result_hash !== null) !== (t.job_state === 'SUCCEEDED')) ||
        (t.job_state === 'QUEUED' && t.attempts !== 0) ||
        (!['QUEUED','CANCELLED'].includes(t.job_state) && t.attempts !== 1)) throw new Error('schema')
    return {step:index+1,jobId:t.job_id,state:t.state,jobState:t.job_state,attempts:t.attempts,resultHash:t.result_hash as string|null}
  })
  const [first, second] = tasks
  const projected = second.jobState === 'QUEUED' && first.jobState !== 'SUCCEEDED'
    ? ['FAILED','CANCELLED'].includes(first.jobState) ? 'BLOCKED' : 'WAITING_DEPENDENCY' : second.jobState
  if (first.jobId === second.jobId || first.state !== first.jobState || second.state !== projected ||
      ((second.attempts > 0 || !['QUEUED','CANCELLED'].includes(second.jobState)) && first.jobState !== 'SUCCEEDED') ||
      raw.all_tasks_succeeded !== tasks.every(t => t.state === 'SUCCEEDED')) throw new Error('schema')
  return {id:raw.id,project:raw.project,worker:raw.target_worker,paused:raw.paused,globalPaused:raw.global_intake_paused,
    revision:raw.revision,createdAt:raw.created_at,allSucceeded:raw.all_tasks_succeeded,tasks}
}
function parsePlans(value: unknown): Plan[] {
  const envelope = object(value)
  if (!envelope || !hasFields(envelope,['ok','plans']) || envelope.ok !== true) throw new Error('schema')
  const list = envelope.plans
  if (!Array.isArray(list) || list.length > 50) throw new Error('schema')
  const plans = list.map(parsePlan)
  const jobIds = plans.flatMap(p => p.tasks.map(t => t.jobId))
  if (new Set(plans.map(p => p.id)).size !== plans.length || new Set(jobIds).size !== jobIds.length) throw new Error('schema')
  return plans
}
function decodeReport(value: unknown): Report | null {
  const raw = object(value)
  // Accept only read-only audit reports. Do not display arbitrary output or error text.
  if (!raw || raw.status !== 'OK' || raw.install_performed !== false || typeof raw.scan_truncated !== 'boolean' ||
      !safeLabels(raw.project_stacks, 40) || !Array.isArray(raw.tools) || raw.tools.length > 64) return null
  const tools: Tool[] = []
  for (const candidate of raw.tools) {
    const t = object(candidate)
    if (!t || typeof t.id !== 'string' || !toolIdPattern.test(t.id) || typeof t.required !== 'boolean' ||
      typeof t.status !== 'string' || !toolStates.has(t.status) || typeof t.health_check !== 'string' || !healthStates.has(t.health_check) ||
      typeof t.install_status !== 'string' || !installStates.has(t.install_status) || !safeLabels(t.capabilities, 16) ||
      (t.version !== null && (typeof t.version !== 'string' || !/^[0-9A-Za-z._+-]{1,70}$/.test(t.version))) ||
      (t.provenance_sha256 !== null && (typeof t.provenance_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(t.provenance_sha256)))) return null
    tools.push({ id:t.id, required:t.required, status:t.status, version:t.version as string|null, provenance:t.provenance_sha256 as string|null,
      health:t.health_check, install:t.install_status, capabilities:t.capabilities })
  }
  if (new Set(tools.map(t => t.id)).size !== tools.length) return null
  return { stacks:raw.project_stacks, tools, truncated:raw.scan_truncated }
}
function canonicalOrigin(input: string): string {
  const url = new URL(input.trim())
  if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || url.pathname !== '/' || url.search || url.hash) throw new Error('origin')
  return url.origin
}
function validProject(path: string) {
  return path.length <= 160 && (path === '.' || /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}(\/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}){0,7}$/.test(path))
}

class RequestError extends Error { constructor(readonly status: number) { super('http') } }
async function request(connection: Connection, operation: AbortController, path: string, body?: unknown): Promise<unknown> {
  const timeout = setTimeout(() => operation.abort(), 15000)
  try {
    const response = await fetch(connection.origin + path, {
      method: body === undefined ? 'GET' : 'POST', credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
      headers: { Authorization: `Bearer ${connection.token}`, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body), signal: operation.signal,
    })
    if (!response.ok) { void response.body?.cancel().catch(() => undefined); throw new RequestError(response.status) }
    const reader = response.body?.getReader()
    if (!reader) throw new Error('schema')
    const decoder = new TextDecoder('utf-8', { fatal: true })
    let buffer = '', size = 0
    try {
      while (true) {
        const piece = await reader.read()
        if (piece.done) break
        size += piece.value.length
        if (size > maxBytes) { await reader.cancel(); throw new Error('schema') }
        buffer += decoder.decode(piece.value, { stream:true })
      }
      buffer += decoder.decode()
    } finally { void reader.cancel().catch(() => undefined); reader.releaseLock() }
    const value: unknown = JSON.parse(buffer)
    if (object(value)?.ok !== true) throw new Error('schema')
    return value
  } finally { clearTimeout(timeout) }
}
function errorMessage(error: unknown) {
  if (error instanceof RequestError) {
    if (error.status === 401) return 'Sitzung ungültig oder abgelaufen. Erneut verbinden.'
    if (error.status === 403) return 'Keine Administratorberechtigung.'
    if (error.status === 409) return 'Konflikt oder Auftragsannahme pausiert. Status neu laden, nicht blind wiederholen.'
    return `Server meldet HTTP ${error.status}.`
  }
  if (error instanceof SyntaxError || error instanceof Error && error.message === 'schema') return 'Antwort entspricht nicht dem erwarteten API-Schema.'
  return 'Keine bestätigte Antwort: Netzwerk, HTTPS, Zeitlimit oder CORS (VC_CORS_ORIGIN) prüfen.'
}

export function InfinityControl() {
  const connection = useRef<Connection | null>(null)
  const active = useRef<AbortController | null>(null)
  const tokenInput = useRef<HTMLInputElement | null>(null)
  const [origin, setOrigin] = useState('')
  const [authorized, setAuthorized] = useState(false)
  const [connected, setConnected] = useState(false)
  const [busy, setBusy] = useState(false)
  const [policy, setPolicy] = useState<Policy | null>(null)
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [plans, setPlans] = useState<Plan[] | null>(null)
  const [planUnsupported,setPlanUnsupported] = useState(false)
  const [worker,setWorker] = useState('')
  const [project, setProject] = useState('.')
  const [status, setStatus] = useState('Nicht verbunden. Keine automatischen Netzwerkanfragen.')
  useEffect(() => () => {active.current?.abort(); active.current = null; connection.current = null}, [])

  function disconnect() {
    active.current?.abort(); active.current = null; connection.current = null
    if (tokenInput.current) tokenInput.current.value = ''
    setConnected(false); setBusy(false); setAuthorized(false); setPolicy(null); setJobs(null); setDetail(null); setPlans(null); setPlanUnsupported(false)
    setStatus('Sitzung aus diesem Tab entfernt.')
  }

  async function perform(action: (c: Connection, op: AbortController) => Promise<void>, mutation = false) {
    const c = connection.current
    if (!c || active.current) return
    const op = new AbortController(); active.current = op
    setBusy(true); setStatus('Warte auf Serverantwort …')
    try { await action(c, op) }
    catch (error) {
      if (active.current !== op) return
      setPolicy(null); setJobs(null); setDetail(null); setPlans(null); setPlanUnsupported(false)
      if (error instanceof RequestError && (error.status === 401 || error.status === 403)) { connection.current = null; setConnected(false); setAuthorized(false) }
      setStatus(errorMessage(error) + (mutation ? ' Änderung kann bereits angenommen worden sein.' : ''))
    } finally {
      if (active.current === op) { active.current = null; setBusy(false) }
    }
  }
  async function refresh(c: Connection, op: AbortController) {
    const p = parsePolicy(await request(c, op, policyPath))
    const j = parseJobs(await request(c, op, jobPath))
    let planList: Plan[] | null = null, unsupported = false
    try { planList = parsePlans(await request(c,op,planPath)) }
    catch (error) { if (error instanceof RequestError && error.status === 404) unsupported = true; else throw error }
    if (active.current !== op) return
    setPolicy(p); setJobs(j); setDetail(null); setPlans(planList); setPlanUnsupported(unsupported); setStatus('Auftragsstatus vom Server bestätigt.'); setConnected(true)
  }
  function connect(event: FormEvent) {
    event.preventDefault()
    if (active.current || connection.current || !authorized) return
    const token = tokenInput.current?.value ?? ''
    let approved: string
    try { approved = canonicalOrigin(origin) } catch { setStatus('Nur eine HTTPS-Serveradresse ohne Pfad, Zugangsdaten, Query oder Fragment ist erlaubt.'); return }
    if (!/^[a-fA-F0-9]{48}$/.test(token)) { setStatus('Ein gültiger VillaComputer-Administrator-Sitzungstoken wird benötigt.'); return }
    if (tokenInput.current) tokenInput.current.value = ''
    setOrigin(approved); connection.current = { origin: approved, token }; setConnected(true)
    void perform(refresh)
  }
  function changePause() {
    if (!policy) return
    const previous = policy
    void perform(async (c, op) => {
      const p = parsePolicy(await request(c, op, policyPath, { paused:!previous.paused, expected_revision:previous.revision }))
      if (active.current !== op) return
      setPolicy(p)
      const updatedPlans = plans ? parsePlans(await request(c,op,planPath)) : null
      if (active.current !== op) return
      if (updatedPlans) setPlans(updatedPlans)
      setStatus(`Server bestätigt: ${p.paused ? 'Auftragsannahme pausiert' : 'Auftragsannahme freigegeben'}.`)
    }, true)
  }
  function queue(event: FormEvent) {
    event.preventDefault()
    if (!policy || policy.paused || !validProject(project)) return
    const id = 'forge-' + crypto.randomUUID()
    void perform(async (c, op) => {
      const result = parseJob(object(await request(c, op, jobPath, {id,kind:'tool_forge_audit',max_attempts:1,payload:{project}}))?.job)
      if (result.id !== id || result.kind !== 'tool_forge_audit') throw new Error('schema')
      if (active.current !== op) return
      await refresh(c, op)
      if (active.current === op) setStatus(`Auftrag ${id} angenommen. Ausführung durch einen verfügbaren Worker erforderlich.`)
    }, true)
  }
  function createPlan(event: FormEvent) {
    event.preventDefault()
    if (!policy || policy.paused || !plans || !validProject(project) || !workerIdPattern.test(worker)) return
    const id = 'plan-' + crypto.randomUUID()
    const target = worker, targetProject = project
    void perform(async (c,op) => {
      const plan = parsePlan(object(await request(c,op,planPath,{id,project:targetProject,target_worker:target}))?.plan)
      if (plan.id !== id || plan.worker !== target || plan.project !== targetProject) throw new Error('schema')
      if (active.current !== op) return
      await refresh(c,op)
      if (active.current === op) setStatus('Audit-Plan angenommen. Ausführung wird vom Zielworker bestätigt.')
    },true)
  }
  function refreshPlan(plan: Plan, pause?: boolean) {
    void perform(async (c,op) => {
      const updated = parsePlan(object(await request(c,op,planPath+'/'+encodeURIComponent(plan.id),
        pause === undefined ? undefined : {paused:pause,expected_revision:plan.revision}))?.plan)
      if (updated.id !== plan.id || updated.worker !== plan.worker || updated.project !== plan.project ||
          updated.createdAt !== plan.createdAt || updated.tasks.some((task,i)=>task.jobId !== plan.tasks[i].jobId) ||
          updated.revision < plan.revision || (pause !== undefined && (updated.paused !== pause || updated.revision !== plan.revision + 1))) throw new Error('schema')
      if (active.current !== op) return
      setPlans(current=>current?.map(p=>p.id===updated.id ? updated : p) ?? null)
      setStatus(pause === undefined ? 'Audit-Planstatus vom Server bestätigt.' : 'Neue Plan-Zuweisungen vom Server aktualisiert.')
    },pause !== undefined)
  }
  function inspect(job: Job) {
    void perform(async (c, op) => {
      const raw = object(object(await request(c, op, `${jobPath}/${encodeURIComponent(job.id)}`))?.job)
      const result = parseJob(raw)
      if (!raw || result.id !== job.id || result.kind !== job.kind) throw new Error('schema')
      const report = result.kind === 'tool_forge_audit' && result.state === 'SUCCEEDED' ? decodeReport(raw.result) : null
      if (active.current !== op) return
      setDetail({job:result,report}); setJobs(previous => previous?.map(item => item.id === job.id ? result : item) ?? null)
      setStatus('Detailstatus vom Server bestätigt.')
    })
  }

  return <section className={styles.section} id="development" aria-labelledby="development-title">
    <header className={styles.header}>
      <div><p className={styles.kicker}>Quantum Infinity · Development</p><h2 id="development-title">Live Development Center</h2></div>
      <span className={styles.badge} data-ready={policy !== null}>{policy ? 'API geprüft' : connected ? 'Token lokal geladen' : 'Nicht verbunden'}</span>
    </header>
    <div className={styles.panel}>
      <p className={styles.muted}>Verbinde ausschließlich deinen autorisierten VillaComputer-Backend-Ursprung. Ein Administrator-Sitzungstoken bleibt im Tab-Speicher; keine automatische Anmeldung oder Weiterleitung. Tool Forge prüft lokale Werkzeuge, installiert aber nichts. Bei getrennten Web- und Backend-Ursprüngen muss der Server VC_CORS_ORIGIN auf den exakten Web-Ursprung setzen.</p>
      {!connected ? <form className={styles.form} onSubmit={connect} autoComplete="off">
        <label htmlFor="infinity-origin">Autorisierter HTTPS-Backend-Ursprung</label>
        <input id="infinity-origin" type="url" maxLength={200} required value={origin} onChange={event => {setOrigin(event.target.value); setAuthorized(false)}} placeholder="https://…" autoComplete="off" />
        <label htmlFor="infinity-token">Admin-Sitzungstoken</label>
        <input id="infinity-token" ref={tokenInput} type="password" required maxLength={48} autoComplete="off" spellCheck={false} />
        <label className={styles.check}><input type="checkbox" checked={authorized} onChange={event => setAuthorized(event.target.checked)} />Ich bin berechtigt, dieses Backend mit dem angegebenen Token zu verwenden.</label>
        <button type="submit" disabled={!authorized || busy}>Verbinden und prüfen</button>
      </form> : <div className={styles.controls}>
        <span className={styles.muted}>{origin}</span>
        <button type="button" className={styles.alt} disabled={busy} onClick={() => void perform(refresh)}>Status aktualisieren</button>
        <button type="button" className={styles.alt} onClick={disconnect}>Sitzung trennen</button>
      </div>}
      <p className={styles.status} role="status" aria-atomic="true">{status}</p>
    </div>
    {policy && <div className={styles.panel}>
      <h3>Auftragsannahme</h3>
      <p className={styles.state}>{policy.paused ? 'Pausiert' : 'Freigegeben'} · Revision {policy.revision}</p>
      <p className={styles.muted}>Betrifft neue Infinity-Aufträge und Zuweisungen. Bereits laufende Prozesse werden dadurch nicht beendet.</p>
      <button type="button" disabled={busy} onClick={changePause}>{policy.paused ? 'Auftragsannahme freigeben' : 'Auftragsannahme pausieren'}</button>
      <form className={styles.form} onSubmit={queue}>
        <label htmlFor="infinity-project">Relativer Projektpfad im autorisierten Worker-Verzeichnis</label>
        <input id="infinity-project" value={project} maxLength={160} onChange={event => setProject(event.target.value)} />
        <button type="submit" disabled={busy || policy.paused || !validProject(project)}>Tool Forge-Audit anfordern</button>
      </form>
    </div>}
    {planUnsupported && <div className={styles.panel}><h3>Persistente Audit-Pläne</h3><p className={styles.muted}>Dieser Backend-Stand unterstützt die Plan-API noch nicht. Bestehende Tool-Forge-Aufträge bleiben verfügbar.</p></div>}
    {plans && policy && <div className={styles.panel}>
      <h3>Persistente Audit-Pläne</h3>
      <p className={styles.muted}>Zwei echte lokale Prüfaufträge: Werkzeug-Inventar, danach isolierte Python-Syntax. Nur für einen individuell registrierten, autorisierten Worker mit freigegebenem Projekt. Keine Installation oder Release-Freigabe.</p>
      <form className={styles.form} onSubmit={createPlan}>
        <label htmlFor="plan-worker">Zielworker-ID (individuell registriert)</label>
        <input id="plan-worker" value={worker} maxLength={64} onChange={event=>setWorker(event.target.value)} autoComplete="off" spellCheck={false} required />
        <p className={styles.muted}>Projektpfad: {project}</p>
        <button type="submit" disabled={busy || policy.paused || !validProject(project) || !workerIdPattern.test(worker)}>Audit-Plan anfordern</button>
      </form>
      {!plans.length && <p>Keine Audit-Pläne vorhanden.</p>}
      {plans.map(plan=><article className={styles.row} key={plan.id} aria-label={'Audit-Plan '+plan.id}>
        <div><strong>{plan.id}</strong><p className={styles.muted}>Worker: {plan.worker} · Projekt: {plan.project}</p>
          <p className={styles.state}>{plan.paused ? 'Plan-Zuweisung pausiert' : 'Plan-Zuweisung freigegeben'} · Revision {plan.revision}</p>
          {plan.globalPaused && <p>Globale Auftragsannahme pausiert.</p>}
          <ol>{plan.tasks.map(task=><li key={task.jobId}><strong>{task.step===1?'Tool Forge-Inventar':'Isolierte Python-Syntax'}</strong>
            <p>{planStates[task.state]} · Versuch {task.attempts}/1</p>
            {task.resultHash && <p className={styles.muted}>Ergebnis-SHA-256: <code>{task.resultHash}</code></p>}
          </li>)}</ol>
          <p className={styles.muted}>{plan.allSucceeded?'Beide Audit-Aufgaben abgeschlossen.':'Audit-Abschluss nicht bestätigt.'} Keine Release-Freigabe. Bereits laufende Prozesse werden durch Pause nicht beendet.</p>
          <div className={styles.controls}>
            <button type="button" className={styles.alt} disabled={busy} onClick={()=>refreshPlan(plan)}>Planstatus laden</button>
            <button type="button" disabled={busy} onClick={()=>refreshPlan(plan,!plan.paused)}>{plan.paused?'Plan fortsetzen':'Plan pausieren'}</button>
          </div>
        </div>
      </article>)}
    </div>}
    {jobs && <div className={styles.panel}>
      <h3>Infinity-Aufträge</h3><p className={styles.muted}>Letzte bestätigte Auftragsliste (bis zu 100 Serveraufträge, gefiltert nach Infinity-Typ).</p>
      {!jobs.length && <p>Keine Infinity-Aufträge in dieser Liste.</p>}
      {jobs.map(job => <div className={styles.row} key={job.id}>
        <div><strong>{job.id}</strong><p className={styles.muted}>{job.kind} · {states[job.state]} · Versuch {job.attempts}/{job.maxAttempts}</p></div>
        <button type="button" className={styles.alt} disabled={busy} onClick={() => inspect(job)}>Details laden</button>
      </div>)}
    </div>}
    {detail && <div className={styles.panel}>
      <h3>{detail.job.id}</h3><p className={styles.state}>{states[detail.job.state]}</p>
      {detail.report ? <>
        <p>Projekt-Stacks: {detail.report.stacks.join(' · ') || 'Keine erkannt'}{detail.report.truncated ? ' (Teilscan)' : ''}</p>
        <p className={styles.muted}>Installationen: keine. Fingerabdrücke sind lokale Prüfsummen, keine Hersteller-Signatur.</p>
        {detail.report.tools.map(tool => <article className={styles.row} key={tool.id}>
          <div><strong>{tool.id} {tool.required ? '· benötigt' : ''}</strong><p>{tool.status} · {tool.version ?? 'Version nicht bestätigt'}</p><p className={styles.muted}>{tool.health} · {tool.install}</p>
            <p className={styles.muted}>{tool.capabilities.join(' · ')}</p>{tool.provenance && <p className={styles.muted}>SHA-256: <code>{tool.provenance}</code></p>}</div>
        </article>)}
      </> : <p className={styles.muted}>{detail.job.kind === 'tool_forge_audit' && detail.job.state === 'SUCCEEDED' ? 'Kein validierter Tool-Forge-Bericht verfügbar.' : 'Für diesen Auftragszustand oder Typ wird kein Bericht angezeigt.'}</p>}
    </div>}
  </section>
}
