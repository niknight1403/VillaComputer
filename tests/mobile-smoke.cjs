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
