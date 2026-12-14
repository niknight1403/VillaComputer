const assert = require('node:assert/strict')
const { chromium } = require('playwright')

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
      for (const [label, hash] of [['Dienste','#services'],['Audit','#audit'],['Release','#release'],['Übersicht','#overview']]) {
        const link = nav.getByRole('link', {name:label})
        const box = await link.boundingBox()
        assert.ok(box && box.height >= 44)
        await link.click()
        await page.waitForURL('**/' + hash)
        assert.equal(await page.locator(hash).count(),1)
      }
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
