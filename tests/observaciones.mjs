import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { preview } from 'vite';

const require = createRequire(import.meta.url);
const out = new URL(process.env.PIURA_GOES_TEST_DIR ?? '../../Pruebas/Fase C/', import.meta.url);
await mkdir(out, { recursive: true });
const data = JSON.parse(await readFile('.observaciones/manifest.json', 'utf8'));
assert(data.observations.length >= 3);
const latest = data.observations.at(-1);
const prior = data.observations.at(-2);
const timeInPiura = (iso) => new Intl.DateTimeFormat('es-PE', {
  timeZone: 'America/Lima', hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
}).format(new Date(iso));
const actualBytes = await readFile(`.observaciones/${latest.asset_url}`);
assert.equal(createHash('sha256').update(actualBytes).digest('hex'), latest.checksum);

const server = await preview({ preview: { host: '127.0.0.1', port: 0 } });
const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.PIURA_BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
  });
  const context = await browser.newContext({
    viewport: { width: 390, height: 880 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  const errors = [];
  const external = [];
  page.on('pageerror', (error) => errors.push(error.message));
  let variant = 'original';
  let manifestRequests = 0;
  let corruptImage = false;
  const dataView = page.locator('.leaflet-observation-pane img');
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      if (url.hostname === 'tile.openstreetmap.org' && url.pathname.endsWith('.png')) {
        return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/9ioAAAAASUVORK5CYII=', 'base64') });
      }
      external.push(url.href);
      return route.abort();
    }
    if (url.pathname === '/observaciones/manifest.json') {
      manifestRequests++;
      if (variant === 'no-data') return route.fulfill({ status: 503 });
      if (variant !== 'original') {
        const value = structuredClone(data);
        if (variant === 'stale-live') value.mode = 'live';
        if (variant === 'gap') value.observations.splice(-2, 1);
        if (variant === 'duplicate') value.observations[0] = value.observations[1];
        if (variant === 'unordered') value.observations.reverse();
        if (variant === 'quality') value.observations.at(-1).quality_flags.valid_pixels = 0;
        if (variant === 'time') value.observations.at(-1).observed_at = '2026-02-30T08:00:00.000Z';
        if (variant === 'poll') {
          const observations = value.observations.slice(0, -1);
          value.observations = observations;
          value.latest_obs_id = observations.at(-1).id;
        }
        return route.fulfill({ json: value });
      }
    }
    if (corruptImage && url.pathname === `/observaciones/${latest.asset_url}`) {
      const corrupt = Buffer.from(actualBytes);
      corrupt[corrupt.length - 1] ^= 1;
      return route.fulfill({ body: corrupt, contentType: 'image/png' });
    }
    return route.continue();
  });

  if (data.mode === 'archive') {
    const initialManifest = page.waitForResponse((response) => new URL(response.url()).pathname === '/observaciones/manifest.json');
    await page.goto(origin);
    await initialManifest;
    assert(!(await page.locator('#demo-history').isVisible()));
    assert.equal(await dataView.count(), 0);
    assert(!(await page.getByRole('button', { name: 'Ver modo demo' }).isVisible()));
    await page.locator('#map[data-loaded="true"]').waitFor();
    assert(await page.locator('#windy-link').isVisible());
    for (const width of [320, 360, 390, 1024]) {
      await page.setViewportSize({ width, height: 880 });
      const metrics = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth > innerWidth,
        target: document.querySelector('#windy-link').getBoundingClientRect().height,
      }));
      assert(!metrics.overflow, 'Desbordamiento de portada a ' + width + ' px');
      assert(metrics.target >= 48, 'Acceso al mapa en vivo menor de 48 px');
    }
    await page.setViewportSize({ width: 390, height: 880 });
    await page.screenshot({ path: fileURLToPath(new URL('Portada móvil.png', out)), fullPage: true });
    await page.locator('.local-panels').screenshot({ path: fileURLToPath(new URL('Fuentes oficiales.png', out)) });
  }
  variant = 'stale-live';
  await page.clock.setFixedTime(Math.max(Date.now(), Date.parse(latest.observed_at) + 31 * 60_000));
  await page.goto(origin);
  await page.getByText('Captura anterior', { exact: true }).waitFor();
  await page.getByText(/tiene 30 minutos o más/).waitFor();
  await dataView.waitFor();
  await page.screenshot({ path: fileURLToPath(new URL('Aviso de captura anterior.png', out)), fullPage: true });
  await page.clock.setFixedTime(Date.now());
  variant = 'original';
  await page.goto(origin + '/?archivo=1');
  await page.waitForSelector('[data-loaded="true"]');
  await dataView.waitFor();
  assert.equal(await page.locator('#current-time').innerText(), timeInPiura(latest.observed_at));
  assert.equal(await page.locator('#mode-badge').innerText(), data.mode === 'archive' ? 'Archivo GOES-19' : 'GOES-19');
  assert(await page.locator('#capture-age').isVisible());
  const mapHeight = await page.locator('#map').evaluate((map) => map.clientHeight);
  assert(mapHeight >= 450);
  await page.getByRole('button', { name: 'Pantalla completa', exact: true }).tap();
  const full = page.getByRole('dialog', { name: 'Mapa de Piura en pantalla completa' });
  await full.waitFor();
  assert.equal(await full.locator('#map').evaluate((map) => map.clientHeight), 880);
  assert.equal(await full.locator('.place-caption:not(.ocean-label)').count(), 8);
  await page.screenshot({ path: fileURLToPath(new URL('Pantalla completa.png', out)) });
  await page.keyboard.press('Escape');
  await full.waitFor({ state: 'hidden' });
  assert.equal(await page.locator('#map').evaluate((map) => map.clientHeight), mapHeight);
  assert.equal(await page.locator(':focus').getAttribute('id'), 'map-expand');
  const shortcuts = page.getByRole('navigation', { name: 'Secciones de Piura Ahora' });
  await shortcuts.getByRole('link', { name: 'Lluvia y avisos' }).tap();
  assert.equal(new URL(page.url()).hash, '#avisos');
  const rainfall = page.getByRole('link', { name: /Lluvia acumulada/ });
  assert.match(await rainfall.getAttribute('href'), /monitoreo-precipitacion\.php$/);
  await shortcuts.getByRole('link', { name: 'Río Piura' }).tap();
  assert.equal(new URL(page.url()).hash, '#rio');
  const menuTop = await shortcuts.evaluate((menu) => menu.getBoundingClientRect().top);
  assert(menuTop >= 0 && menuTop < 80, 'Los accesos siguen visibles al consultar el río');
  assert.match(await page.getByRole('link', { name: /Ver cuánta agua lleva el río/ }).getAttribute('href'), /monitoreo-hidrologico$/);
  await shortcuts.getByRole('link', { name: 'Mapa', exact: true }).tap();
  const windy = page.getByRole('link', { name: /Mapa en vivo/ });
  const regionalLink = await windy.getAttribute('href');
  const province = page.getByLabel('Provincia', { exact: true });
  await province.selectOption('talara');
  assert.notEqual(await windy.getAttribute('href'), regionalLink);
  await province.selectOption('region');
  assert.equal(await windy.getAttribute('href'), regionalLink);
  const installLink = await page.locator('link[rel=manifest]').getAttribute('href');
  const installManifest = await (await page.request.get(new URL(installLink, origin).href)).json();
  assert.equal(installManifest.display, 'standalone');
  assert(installManifest.icons.some((icon) => icon.sizes === '512x512'));
  await page.locator('.map-key summary').tap();
  const swatches = await page.locator('.ir-legend li span').evaluateAll((items) => items.map((item) => item.style.background));
  assert.deepEqual(swatches.slice(0, 2), ['rgb(218, 39, 43)', 'rgb(255, 143, 36)']);
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: fileURLToPath(new URL('Mapa y leyenda.png', out)), fullPage: true });
  const layer = page.getByLabel('Capa satelital');
  await layer.focus();
  assert.equal(await page.locator(':focus').getAttribute('id'), 'satellite-layer');
  await layer.selectOption('0.45');
  assert.equal(await layer.inputValue(), '0.45');
  await page.waitForFunction((opacity) => {
    const pane = document.querySelector('.leaflet-observation-pane');
    return pane && getComputedStyle(pane).opacity === opacity;
  }, '0.45');
  await layer.selectOption('0');
  await page.locator('#prev').click();
  await dataView.waitFor();
  await page.waitForFunction(() => {
    const pane = document.querySelector('.leaflet-observation-pane');
    return pane && getComputedStyle(pane).opacity === '0';
  });
  await layer.selectOption('0.72');
  await page.locator('.map-key summary').tap();
  await page.locator('#reset-time').click();
  await dataView.waitFor();
  assert.deepEqual(await dataView.evaluate((img) => [img.naturalWidth, img.naturalHeight]),
    [latest.size.width, latest.size.height]);
  const width = await page.evaluate(() => ({ viewport: innerWidth, page: document.documentElement.scrollWidth }));
  assert.equal(width.viewport, width.page);
  const captureReadyAt = await page.evaluate(() => Math.round(performance.now()));
  await page.screenshot({ path: fileURLToPath(new URL('GOES móvil.png', out)), fullPage: true });
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  const violations = await page.evaluate(async () => (await window.axe.run({
    runOnly: { type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa'] },
  })).violations.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target) })));
  assert.deepEqual(violations, []);

  await page.getByRole('button', { name: 'Imagen anterior', exact: true }).tap();
  await dataView.waitFor();
  assert.equal(await page.locator('#current-time').innerText(), timeInPiura(prior.observed_at));
  await page.getByRole('button', { name: 'Ir a la última captura' }).tap();
  await dataView.waitFor();
  await page.getByRole('button', { name: 'Reproducir' }).tap();
  await page.waitForFunction((time) => document.querySelector('#current-time').textContent === time,
    timeInPiura(data.observations[1].observed_at));
  await page.getByRole('button', { name: 'Pausar' }).tap();
  await page.getByRole('button', { name: 'Ir a la última captura' }).tap();
  await dataView.waitFor();
  await context.setOffline(true);
  await page.locator('#network-note').waitFor({ state: 'visible' });
  assert(await dataView.isVisible());
  assert(await page.locator('#capture-age').isVisible());
  await context.setOffline(false);

  variant = 'gap';
  await page.reload();
  await dataView.waitFor();
  await page.getByRole('button', { name: 'Imagen anterior', exact: true }).tap();
  assert.equal(await dataView.count(), 0);
  assert(await page.locator('#history-gaps').isVisible());
  assert.match(await page.locator('#frame-notice').innerText(), /sin captura|No hay una captura/i);
  await page.screenshot({ path: fileURLToPath(new URL('GOES hueco.png', out)), fullPage: true });

  for (const failing of ['duplicate', 'unordered', 'time', 'quality', 'no-data']) {
    variant = failing;
    await page.reload();
    await page.getByRole('heading', { name: 'Sin capturas disponibles' }).waitFor();
    assert.equal(await dataView.count(), 0);
  }

  variant = 'original';
  corruptImage = true;
  await page.reload();
  await page.getByText('No se pudo verificar o cargar esta imagen.').waitFor();
  assert.equal(await dataView.count(), 0);
  corruptImage = false;

  variant = 'poll';
  await page.clock.install();
  await page.reload();
  await dataView.waitFor();
  assert.equal(await page.locator('#current-time').innerText(), timeInPiura(prior.observed_at));
  const before = manifestRequests;
  variant = 'original';
  await page.clock.fastForward(61_000);
  await page.waitForFunction((time) => document.querySelector('#current-time').textContent === time,
    timeInPiura(latest.observed_at));
  await dataView.waitFor();
  assert(manifestRequests > before);
  variant = 'no-data';
  await page.clock.fastForward(61_000);
  await page.getByText('Actualización incompleta. Se conservan las capturas verificadas.').waitFor();
  assert(await dataView.isVisible());
  assert.equal(await page.locator('#current-time').innerText(), timeInPiura(latest.observed_at));
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);

  const evidence = {
    mode: data.mode, frames: data.observations.length, lastImage: latest.id,
    previewLocalReadyMs: captureReadyAt, latestPngBytes: actualBytes.length,
    checks: ['fecha y hora Perú', 'avance, reproducción y última captura', 'desconexión',
      'hueco explícito', 'manifiestos inválidos', 'PNG corrupto', 'sondeo y conservación'],
    axeViolations: violations.length, remoteRequests: external.length,
  };
  await writeFile(new URL('Visor.json', out), JSON.stringify(evidence, null, 2) + '\n');
  console.log(evidence);
} finally {
  await browser?.close();
  await new Promise((resolve, reject) => server.httpServer.close((error) => error ? reject(error) : resolve()));
}
