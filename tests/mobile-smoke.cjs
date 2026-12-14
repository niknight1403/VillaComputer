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
      assert.deepEqual(errors, [])
      await page.close()
      console.log('PASS', viewport)
    }
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
