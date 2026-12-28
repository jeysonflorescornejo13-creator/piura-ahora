import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { chromium } from 'playwright-core';
import { preview } from 'vite';

const require = createRequire(import.meta.url);
const evidence = new URL(process.env.PIURA_MOTION_TEST_DIR ?? '../../Pruebas/Fase D/', import.meta.url);
await mkdir(evidence, { recursive: true });
const manifest = JSON.parse(await readFile('.estimaciones/archive/manifest.json', 'utf8'));
const server = await preview({ preview: { host: '127.0.0.1', port: 0 } });
const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
let browser;
try {
  const disabled = await fetch(origin + '/estimaciones/archive/manifest.json');
  assert.equal(disabled.status, 404);
  process.env.PIURA_LAB = '1';
  const allowed = await fetch(origin + '/estimaciones/archive/manifest.json');
  assert.equal(allowed.status, 200);
  assert.equal(allowed.headers.get('cache-control'), 'no-store');
  browser = await chromium.launch({
    executablePath: process.env.PIURA_BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
  });
  const page = await browser.newPage({
    viewport: { width: 390, height: 880 }, hasTouch: true, isMobile: true,
  });
  let badHorizon = false;
  let otherMode = false;
  const external = [];
  const browserErrors = [];
  page.on('pageerror', (error) => browserErrors.push(error.message));
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      if (url.hostname === 'tile.openstreetmap.org' && url.pathname.endsWith('.png')) {
        return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/9ioAAAAASUVORK5CYII=', 'base64') });
      }
      external.push(url.href);
      return route.abort();
    }
    if (url.pathname === '/estimaciones/archive/manifest.json' && (badHorizon || otherMode)) {
      const mutated = structuredClone(manifest);
      if (badHorizon) mutated.frames.at(-1).horizon_min = 70;
      if (otherMode) mutated.mode = 'local';
      return route.fulfill({ json: mutated });
    }
    return route.continue();
  });
  await page.goto(origin + '/laboratorio.html?modo=archive');
  const layer = page.locator('.leaflet-estimate-pane img');
  await layer.waitFor();
  assert(await page.getByText('Ensayo histórico', { exact: false }).isVisible());
  assert(await page.getByRole('heading', { name: 'Estimación experimental' }).isVisible());
  assert(await page.getByRole('button', { name: '+10 min Vencido', exact: true }).isDisabled());
  for (const horizon of [20, 30, 40, 50, 60]) {
    await page.getByRole('button', { name: `+${horizon} min Experimental`, exact: true }).tap();
    await layer.waitFor();
  }
  assert.equal(await page.getByRole('button', { name: '+60 min Experimental', exact: true }).getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('.leaflet-observation-pane img').count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  const violations = await page.evaluate(async () => (await window.axe.run({
    runOnly: { type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa'] },
  })).violations.map(({ id }) => id));
  assert.deepEqual(violations, []);
  await page.screenshot({ path: fileURLToPath(new URL('Laboratorio 60 min.png', evidence)), fullPage: true });

  badHorizon = true;
  await page.reload();
  await page.getByText('Ensayo no disponible en este visor local.').waitFor();
  assert.equal(await layer.count(), 0);
  badHorizon = false;
  otherMode = true;
  await page.reload();
  await page.getByText('Ensayo no disponible en este visor local.').waitFor();
  assert.equal(await layer.count(), 0);
  otherMode = false;

  await page.goto(origin + '/laboratorio.html?modo=local');
  await page.locator('#lab-status').waitFor();
  assert.match(await page.locator('#lab-status').innerText(), /supera 20 min|Ensayo no disponible/);
  await page.screenshot({ path: fileURLToPath(new URL('Laboratorio local 390.png', evidence)), fullPage: true });
  const blocked = await fetch(origin + '/estimaciones/local/' + manifest.frames.find(({ status }) => status === 'ready').asset_url);
  assert.equal(blocked.status, 404);
  assert.equal(await layer.count(), 0);
  await page.goto(origin + '/?archivo=1');
  await page.locator('.leaflet-observation-pane img').waitFor();
  assert.equal(await layer.count(), 0);
  const observations = await (await fetch(origin + '/observaciones/manifest.json')).json();
  assert.deepEqual(observations.estimates, []);
  assert.deepEqual(external, []);
  assert.deepEqual(browserErrors, []);

  const result = { laboratoryPublished: true, localMode: true, invalidHorizonRejected: true,
    wrongModeRejected: true, operationalPolicyEnforced: true, separatedLayers: true, screenshotWidth: 390,
    observedInLaboratory: 0, accessibilityViolations: 0, externalRequests: 0 };
  await writeFile(new URL('Visor.json', evidence), JSON.stringify(result, null, 2) + '\n');
  console.log(result);
} finally {
  await browser?.close();
  await new Promise((resolve, reject) => server.httpServer.close((error) => error ? reject(error) : resolve()));
}
