const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const { execFileSync } = require('node:child_process')

const reports = JSON.parse(execFileSync('python3', ['-B', '-c', `
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from worker.worker import analyze_files

with TemporaryDirectory() as d:
    before = analyze_files(".", base=d)
    for name in ("package.json", "package-lock.json", "pnpm-lock.yaml", "README.md"):
        (Path(d) / name).write_text("fixture", encoding="utf-8")
    legacy = analyze_files(".", base=d)
    for name in ("package-lock.json", "pnpm-lock.yaml"):
        (Path(d) / name).unlink()
    for name in ("bun.lock", "bun.lockb"):
        (Path(d) / name).touch()
    bun_only = analyze_files(".", base=d)
    (Path(d) / "yarn.lock").touch()
    print(json.dumps({"empty": before, "project": legacy, "bunOnly": bun_only,
                      "mixed": analyze_files(".", base=d)}))
`], { encoding: 'utf8' }))

async function verifyProjectReports(page) {
  const panel = page.getByRole('region', {name:'Projektanalyse'})
  assert.equal(await panel.getByRole('status').count(), 1)
  const input = panel.getByLabel('Projektbericht auswählen')
  const requests = []
  const track = request => requests.push([request.method(), request.url()])
  page.on('request', track)
  const upload = (obj) => input.setInputFiles({
    name: 'inventory.json', mimeType:'application/json',
    buffer: Buffer.isBuffer(obj) ? obj : Buffer.from(JSON.stringify(obj)),
  })

  await panel.getByText('Noch kein Projektbericht geladen.', {exact:true}).waitFor()
  await upload(reports.empty)
  await panel.getByText('Der Bericht enthält keine Dateien oder Ordner.', {exact:true}).waitFor()
  await panel.getByText('Keine bekannten Build-Dateien erkannt.', {exact:true}).waitFor()

  await upload({kind:'file_analysis', state:'SUCCEEDED', result:reports.project})
  await panel.getByText('Projektbericht geladen.', {exact:true}).waitFor()
  await panel.getByText('4 Dateien · 0 Ordner', {exact:true}).waitFor()
  const warning = panel.getByText('Lockdateien verschiedener Paketmanager erkannt. Prüfe, welcher zum Projekt gehört.', {exact:true})
  await panel.getByText('Node.js · npm · pnpm', {exact:true}).waitFor()
  await warning.waitFor()

  await upload(reports.bunOnly)
  await panel.getByText('Bun · Node.js', {exact:true}).waitFor()
  assert.equal(await warning.count(), 0, 'two Bun formats are one manager')

  await upload(reports.mixed)
  await panel.getByText('Bun · Node.js · Yarn', {exact:true}).waitFor()
  await warning.waitFor()

  await upload({...reports.mixed, project:{...reports.mixed.project, multiple_node_lockfiles:false}})
  await panel.getByText('Projektbericht konnte nicht gelesen werden.', {exact:true}).waitFor()

  await upload({...reports.project, truncated:true})
  await panel.getByText('Unvollständiger Projektbericht.', {exact:true}).waitFor()
  await panel.getByText('4 Dateien · 0 Ordner (Teilstand)', {exact:true}).waitFor()

  await upload({kind:'file_analysis', state:'RUNNING', result:reports.project})
  await panel.getByText('Projektbericht konnte nicht gelesen werden.', {exact:true}).waitFor()
  assert.equal(await panel.getByText('4 Dateien · 0 Ordner', {exact:false}).count(), 0)
  await upload(Buffer.alloc(256 * 1024 + 1, 0x20))
  await panel.getByText('Projektbericht konnte nicht gelesen werden.', {exact:true}).waitFor()

  await upload(reports.project)
  const remove = panel.getByRole('button', {name:'Bericht entfernen'})
  const buttonBox = await remove.boundingBox()
  assert.ok(buttonBox && buttonBox.height >= 44)
  await remove.click()
  await panel.getByText('Noch kein Projektbericht geladen.', {exact:true}).waitFor()
  assert.equal(await remove.count(), 0)
  assert.deepEqual(requests, [], 'report import/export must not make any network request')
  page.off('request', track)
}

// HTTP contracts exercised in the browser with intercepted fixture responses.
// This is not a deployed backend or live worker acceptance test.
async function verifyInfinityControl(page) {
  const panel = page.getByRole('region', {name:'Live Development Center'})
  const token = 'a'.repeat(48), origin = 'https://vc-ui-fixture.invalid'
  const calls = []
  let paused = false, revision = 0, job = null, plan = null, planApi = true, corruptPlan = false
  const handler = async route => {
    const request = route.request(), path = new URL(request.url()).pathname
    const headers = {'Access-Control-Allow-Origin': 'http://127.0.0.1:3000', 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS'}
    const reply = (json, status=200) => route.fulfill({status, headers, json})
    if (request.method() === 'OPTIONS') return route.fulfill({status:204,headers})
    const auth = await request.headerValue('authorization')
    assert.equal(auth, `Bearer ${token}`)
    calls.push([request.method(), path])
    if (path === '/api/v1/jobs/infinity-policy') {
      if (request.method() === 'POST') {
        const body = request.postDataJSON()
        assert.equal(body.expected_revision, revision)
        paused = body.paused; revision++
      }
      return reply({ok:true,policy:{scope:'infinity_new_job_intake',revision,paused,running_jobs_stopped:false}})
    }
    if (path === '/api/v1/jobs/infinity-plans') {
      if (!planApi) return reply({ok:false},404)
      if (request.method() === 'POST') {
        const body = request.postDataJSON()
        assert.deepEqual(Object.keys(body).sort(),['id','project','target_worker'])
        assert.equal(body.target_worker,'paired'); assert.equal(body.project,'.')
        plan = {id:body.id,project:body.project,target_worker:body.target_worker,mode:'fixed_local_audit',paused:false,
          global_intake_paused:paused,revision:0,created_at:1700000000,running_jobs_stopped:false,release_ready:false,
          all_tasks_succeeded:false,tasks:[
            {step:1,job_id:'audit-first',role:'Tool Hunter',depends_on:[],state:'QUEUED',job_state:'QUEUED',attempts:0,result_hash:null},
            {step:2,job_id:'audit-second',role:'Quality Supervisor',depends_on:[1],state:'WAITING_DEPENDENCY',job_state:'QUEUED',attempts:0,result_hash:null}
          ]}
        return reply({ok:true,plan},201)
      }
      return reply({ok:true,plans:plan?[{...plan,global_intake_paused:paused,...(corruptPlan?{release_ready:true}:{})}]:[]})
    }
    if (plan && path === '/api/v1/jobs/infinity-plans/'+plan.id) {
      if (request.method()==='POST') {
        const body=request.postDataJSON()
        assert.equal(body.expected_revision,plan.revision)
        plan={...plan,paused:body.paused,revision:plan.revision+1}
      } else {
        plan={...plan,tasks:[{...plan.tasks[0],state:'FAILED',job_state:'FAILED',attempts:1},{...plan.tasks[1],state:'BLOCKED'}]}
      }
      return reply({ok:true,plan:{...plan,global_intake_paused:paused}})
    }
    if (path === '/api/v1/jobs') {
      if (request.method() === 'POST') {
        const body = request.postDataJSON()
        assert.deepEqual(body.payload, {project:'.'})
        assert.equal(body.kind,'tool_forge_audit'); assert.equal(body.max_attempts,1)
        job = {id:body.id, kind:body.kind,state:'QUEUED',attempts:0,max_attempts:1}
        return reply({ok:true,job},201)
      }
      return reply({ok:true,jobs:job?[job]:[]})
    }
    if (job && path === `/api/v1/jobs/${job.id}`) {
      job = {...job,state:'SUCCEEDED',attempts:1}
      return reply({ok:true,job:{...job,result:{status:'OK',install_performed:false,scan_truncated:false,project_stacks:['python'],tools:[{
        id:'python',required:true,status:'READY',version:'3.11.0',health_check:'VERSION_OK',install_status:'NOT_REQUIRED',capabilities:['python_runtime'],provenance_sha256:'b'.repeat(64),
      }]}}})
    }
    return reply({ok:false},404)
  }
  await page.route(origin+'/**',handler)
  await panel.getByText('Nicht verbunden. Keine automatischen Netzwerkanfragen.',{exact:true}).waitFor()
  await panel.getByLabel('Autorisierter HTTPS-Backend-Ursprung').fill(origin+'/bad-path')
  await panel.getByLabel('Admin-Sitzungstoken').fill(token)
  assert.equal(await panel.getByRole('button',{name:'Verbinden und prüfen'}).isEnabled(),false)
  await panel.getByRole('checkbox').check()
  await panel.getByRole('button',{name:'Verbinden und prüfen'}).click()
  await panel.getByRole('status').filter({hasText:'Nur eine HTTPS-Serveradresse'}).waitFor()
  assert.equal(calls.length,0)
  await panel.getByLabel('Autorisierter HTTPS-Backend-Ursprung').fill(origin)
  await panel.getByRole('checkbox').check()
  await panel.getByRole('button',{name:'Verbinden und prüfen'}).click()
  await panel.getByText('Auftragsstatus vom Server bestätigt.',{exact:true}).waitFor()
  assert.deepEqual(calls, [['GET','/api/v1/jobs/infinity-policy'],['GET','/api/v1/jobs'],['GET','/api/v1/jobs/infinity-plans']])
  assert.equal(await panel.locator('input[type=password]').count(),0,'token input removed after connect')
  assert.equal(await page.evaluate(token => JSON.stringify(localStorage).includes(token) || JSON.stringify(sessionStorage).includes(token),token),false)
  await panel.getByRole('button',{name:'Auftragsannahme pausieren'}).click()
  await panel.getByText('Pausiert · Revision 1',{exact:true}).waitFor()
  assert.equal(await panel.getByRole('button',{name:'Tool Forge-Audit anfordern'}).isEnabled(),false)
  await panel.getByRole('button',{name:'Auftragsannahme freigeben'}).click()
  await panel.getByText('Freigegeben · Revision 2',{exact:true}).waitFor()
  await panel.getByLabel('Relativer Projektpfad im autorisierten Worker-Verzeichnis').fill('../unsafe')
  assert.equal(await panel.getByRole('button',{name:'Tool Forge-Audit anfordern'}).isEnabled(),false)
  await panel.getByLabel('Relativer Projektpfad im autorisierten Worker-Verzeichnis').fill('.')
  await panel.getByRole('button',{name:'Tool Forge-Audit anfordern'}).click()
  await panel.getByRole('status').filter({hasText:'Ausführung durch einen verfügbaren Worker erforderlich'}).waitFor()
  await panel.getByRole('button',{name:'Details laden'}).click()
  await panel.getByText('READY · 3.11.0',{exact:true}).waitFor()
  await panel.getByText('Installationen: keine. Fingerabdrücke sind lokale Prüfsummen, keine Hersteller-Signatur.',{exact:true}).waitFor()
  const requestPlan = panel.getByRole('button',{name:'Audit-Plan anfordern'})
  assert.equal(await requestPlan.isEnabled(),false)
  await panel.getByLabel('Zielworker-ID (individuell registriert)').fill('../bad')
  assert.equal(await requestPlan.isEnabled(),false)
  await panel.getByLabel('Zielworker-ID (individuell registriert)').fill('paired')
  await requestPlan.click()
  await panel.getByRole('status').filter({hasText:'Audit-Plan angenommen'}).waitFor()
  await panel.getByText('Wartet auf vorherige Aufgabe · Versuch 0/1',{exact:true}).waitFor()
  await panel.getByRole('button',{name:'Plan pausieren'}).click()
  await panel.getByText('Plan-Zuweisung pausiert · Revision 1',{exact:true}).waitFor()
  await panel.getByRole('button',{name:'Plan fortsetzen'}).click()
  await panel.getByText('Plan-Zuweisung freigegeben · Revision 2',{exact:true}).waitFor()
  await panel.getByRole('button',{name:'Planstatus laden'}).click()
  await panel.getByText('Durch fehlgeschlagene Voraussetzung blockiert · Versuch 0/1',{exact:true}).waitFor()
  await panel.getByText(/Audit-Abschluss nicht bestätigt. Keine Release-Freigabe/).waitFor()
  corruptPlan=true
  await panel.getByRole('button',{name:'Status aktualisieren'}).click()
  await panel.getByRole('status').filter({hasText:'Antwort entspricht nicht'}).waitFor()
  assert.equal(await panel.getByRole('button',{name:'Plan fortsetzen'}).count(),0)
  assert.equal(await panel.getByRole('button',{name:'Plan pausieren'}).count(),0)
  corruptPlan=false; planApi=false
  await panel.getByRole('button',{name:'Status aktualisieren'}).click()
  await panel.getByText(/Dieser Backend-Stand unterstützt die Plan-API noch nicht/).waitFor()
  assert.equal(await panel.getByRole('button',{name:'Tool Forge-Audit anfordern'}).isEnabled(),true)

  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
  await panel.getByRole('button',{name:'Sitzung trennen'}).click()
  await panel.getByText('Sitzung aus diesem Tab entfernt.',{exact:true}).waitFor()
  assert.equal(await panel.getByLabel('Admin-Sitzungstoken').inputValue(),'')
  await page.unroute(origin+'/**',handler)
}

async function main() {
  const browser = await chromium.launch({ headless: true })
  try {
    for (const viewport of [{width:320,height:640},{width:375,height:812},{width:430,height:932},{width:844,height:390},{width:1440,height:900}]) {
      const page = await browser.newPage({ viewport, reducedMotion: 'reduce' })
      const errors = []
      page.on('pageerror', err => errors.push(err.message))
      await page.goto('http://127.0.0.1:3000', { waitUntil: 'networkidle' })
      await page.getByRole('heading', { name: 'Dein Compute Control Center' }).waitFor()
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, JSON.stringify(viewport))
      const manifestLink = await page.locator('link[rel="manifest"]').getAttribute('href')
      assert.ok(manifestLink)
      const manifestResponse = await page.request.get(new URL(manifestLink, page.url()).href)
      assert.ok(manifestResponse.ok())
      const manifest = await manifestResponse.json()
      assert.equal(manifest.display, 'standalone')
      assert.equal(manifest.start_url, '/')
      for (const size of [192, 512]) {
        const icon = manifest.icons.find(icon => icon.sizes === size + 'x' + size && icon.purpose === 'any')
        assert.ok(icon)
        const response = await page.request.get(new URL(icon.src, page.url()).href)
        assert.ok(response.ok())
        assert.match(response.headers()['content-type'], /image\/png/)
        const png = await response.body()
        assert.equal(png.subarray(0,8).toString('hex'), '89504e470d0a1a0a')
        assert.equal(png.readUInt32BE(16), size)
        assert.equal(png.readUInt32BE(20), size)
      }
      const help = page.getByText('VillaComputer zum Startbildschirm hinzufügen', {exact:true})
      await help.click()
      assert.ok(await page.getByText('Die Web-App benötigt eine erreichbare HTTPS-Bereitstellung.', {exact:false}).isVisible())
      await help.click()
      const nav = page.getByRole('navigation', { name: 'Dashboard-Navigation' })
      for (const [label, hash] of [['Dienste','#services'],['Projekte','#portfolio'],['Audit','#audit'],['Release','#release'],['Übersicht','#overview']]) {
        const link = nav.getByRole('link', {name:label})
        const box = await link.boundingBox()
        assert.ok(box && box.height >= 44)
        await link.click()
        await page.waitForURL('**/' + hash)
        assert.equal(await page.locator(hash).count(),1)
      }
      await verifyProjectReports(page)
      await verifyInfinityControl(page)
      assert.equal(await page.locator('#release').getByText('Blockiert',{exact:true}).count(),1)
      const audit = require('../RELEASE_GATE.json')
      const pending = audit.gates.filter(check => check.status !== 'VERIFIED').length
      await page.getByRole('link', {name: /offene Prüfungen ansehen/}).click()
      await page.waitForURL('**/#audit')
      assert.equal(await page.locator('#audit details[open] li').count(), pending)
      await page.locator('#audit summary').last().click()
      assert.equal(await page.locator('#audit details[open] li').count(), audit.gates.length)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      assert.deepEqual(errors, [])
      await page.close()
      console.log('PASS', viewport)
    }
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
