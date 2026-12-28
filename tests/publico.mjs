import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { chromium } from 'playwright-core';

const [url, mode] = process.argv.slice(2);
assert(['live', 'archive'].includes(mode));
const origin = new URL(url);
assert.equal(origin.hostname, '127.0.0.1');
const require = createRequire(import.meta.url);
const browser = await chromium.launch({
  executablePath: process.env.PIURA_BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
});

try {
  const page = await browser.newPage({
    viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce',
  });
  const errors = [];
  const remote = [];
  await page.route('**/*', (route) => {
    const requested = new URL(route.request().url());
    if (requested.origin === origin.origin) return route.continue();
    if (requested.hostname === 'tile.openstreetmap.org' && requested.pathname.endsWith('.png')) {
      return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/9ioAAAAASUVORK5CYII=', 'base64') });
    }
    remote.push(requested.href);
    return route.abort();
  });
  page.on('pageerror', (error) => errors.push(error.message));
  if (mode === 'archive') origin.searchParams.set('archivo', '1');
  await page.goto(origin.href);
  await page.locator('#map[data-loaded="true"]').waitFor();
  const image = page.locator('.leaflet-observation-pane img');
  try {
    await image.waitFor({ timeout: 8_000 });
  } catch (error) {
    const diagnostics = await page.locator('#mode-badge, #frame-notice, #update-note').allTextContents();
    throw new Error(diagnostics.join(' | '), { cause: error });
  }
  assert.deepEqual(await image.evaluate((img) => [img.naturalWidth, img.naturalHeight]), [235, 245]);
  const zones = await page.locator('#location option').evaluateAll((items) => items.map((item) => item.value));
  for (const province of ['piura', 'ayabaca', 'huancabamba', 'morropon', 'paita', 'sechura', 'sullana', 'talara']) {
    assert(zones.includes(province));
  }
  assert.equal(await page.locator('#map .place-caption:not(.ocean-label)').count(), 8);
  assert(await page.locator('#capture-age').isVisible());
  const badge = await page.locator('#mode-badge').innerText();
  assert(mode === 'archive' ? badge === 'Archivo GOES-19' : ['GOES-19', 'Captura anterior'].includes(badge));
  const time = await page.locator('#current-time').innerText();
  await page.locator('#play').click();
  await page.waitForFunction((prior) => document.querySelector('#current-time')?.textContent !== prior, time);
  await page.locator('#play').click();
  await page.locator('.map-key summary').click();
  await page.getByLabel('Capa satelital').selectOption('0.45');
  await image.waitFor();
  await page.waitForFunction((opacity) => {
    const pane = document.querySelector('.leaflet-observation-pane');
    return pane && getComputedStyle(pane).opacity === opacity;
  }, '0.45');
  const lab = await page.request.get(new URL('laboratorio.html', origin).href);
  assert.equal(lab.status(), 200);
  assert.match(await lab.text(), /Estimación experimental/);
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  const violations = await page.evaluate(async () => (await window.axe.run({
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
  })).violations.map(({ id }) => id));
  assert.deepEqual(violations, []);
  assert.deepEqual(errors, []);
  assert.deepEqual(remote, []);
  console.log(JSON.stringify({ mode, badge, provinces: 8, width: 360, animation: true,
    overlayOpacity: true, laboratoryHttp: 200, axeViolations: 0, pageErrors: 0, remoteRequests: 0 }));
} finally {
  await browser.close();
}
