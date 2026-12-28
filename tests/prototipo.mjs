import assert from 'node:assert/strict';
import { access, mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gzipSync } from 'node:zlib';
import { createRequire } from 'node:module';
import { chromium } from 'playwright-core';
import { preview } from 'vite';

const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('../../', import.meta.url));
const screenshots = new URL('../../Pruebas/Fase B/', import.meta.url);
await mkdir(screenshots, { recursive: true });
const browsers = [
  process.env.PIURA_BROWSER,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
].filter(Boolean);
let executablePath;
for (const candidate of browsers) {
  try { await access(candidate); executablePath = candidate; break; } catch {}
}
if (!executablePath) throw new Error('Configura PIURA_BROWSER con la ruta de Chromium, Edge o Chrome.');
const server = await preview({ preview: { host: '127.0.0.1', port: 0 } });
const address = server.httpServer.address();
const origin = `http://127.0.0.1:${address.port}`;
let browser;
try {
  browser = await chromium.launch({ executablePath, headless: true });
  const results = [];
  for (const width of [360, 390, 768, 1440]) {
    const context = await browser.newContext({
      viewport: { width, height: width < 768 ? 880 : 960 },
      locale: 'es-PE', reducedMotion: 'reduce', hasTouch: width < 768, isMobile: width < 768,
    });
    const page = await context.newPage();
    const exceptions = [];
    const external = [];
    page.on('pageerror', (error) => exceptions.push(error.message));
    await page.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === '/observaciones/manifest.json' && url.origin === origin) {
        await route.fulfill({ status: 404 });
      } else if (url.origin !== origin) {
        if (url.hostname === 'tile.openstreetmap.org' && url.pathname.endsWith('.png')) {
          await route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/9ioAAAAASUVORK5CYII=', 'base64') });
        } else {
          external.push(url.href);
          await route.abort();
        }
      } else {
        await route.continue();
      }
    });
    await page.goto(origin + '/?demo=1');
    await page.waitForSelector('[data-loaded="true"]');
    const metrics = await page.evaluate(() => {
      const pageWidth = document.documentElement.clientWidth;
      const map = document.querySelector('#map').getBoundingClientRect();
      const labels = [...document.querySelectorAll('.place-caption')]
        .map((label) => {
          const box = label.getBoundingClientRect();
          return { name: label.textContent, x: box.x, y: box.y, right: box.right, bottom: box.bottom };
        });
      return {
        overflow: document.documentElement.scrollWidth > pageWidth,
        mapHeight: Math.round(map.height),
        labels: labels.filter((box) =>
          box.x >= map.left && box.right <= map.right && box.y >= map.top && box.bottom <= map.bottom
        ).map((box) => box.name),
        overlap: labels.flatMap((a, i) => labels.slice(i + 1).filter((b) =>
          a.x < b.right && a.right > b.x && a.y < b.bottom && a.bottom > b.y
        ).map((b) => [a.name, b.name])),
        touch: [...document.querySelectorAll('.map-controls button, #street-toggle, .timeline-controls button, .timeline-controls select, .zone select')]
          .map((control) => Math.round(control.getBoundingClientRect().height)),
      };
    });
    assert(!metrics.overflow, `Desbordamiento a ${width}px`);
    assert(metrics.touch.every((value) => value >= 48), `Control menor de 48px a ${width}px`);
    console.log(JSON.stringify({ width, ...metrics }));
    assert.equal(metrics.labels.length, 8, `Etiquetas dentro del mapa a ${width}px`);
    assert.deepEqual(metrics.overlap, [], `Solapamiento de provincias a ${width}px`);
    assert.equal(await page.locator('#current-time').innerText(), '14:00');
    await page.screenshot({ path: fileURLToPath(new URL(`Visor ${width}.png`, screenshots)), fullPage: true });

    if (width === 360) {
      await page.keyboard.press('Tab');
      assert.equal(await page.locator(':focus').innerText(), 'Ir al visor');
      await page.keyboard.press('Tab');
      assert.equal(await page.locator(':focus').getAttribute('id'), 'help-button');
      await page.keyboard.press('Enter');
      assert(await page.getByRole('dialog').isVisible());
      await page.keyboard.press('Escape');
      assert.equal(await page.locator(':focus').getAttribute('id'), 'help-button');
      const talara = page.locator('#map .place-caption').filter({ hasText: 'Talara' });
      const initial = await talara.boundingBox();
      await page.getByRole('button', { name: 'Acercar mapa' }).tap();
      assert.notDeepEqual(await talara.boundingBox(), initial);
      await page.getByRole('button', { name: 'Centrar mapa en la zona elegida' }).tap();
      assert.deepEqual(await talara.boundingBox(), initial);
      await page.getByLabel('Provincia', { exact: true }).focus();
      await page.keyboard.press('End');
      await page.keyboard.press('Tab');
      assert.equal(await page.locator('#map-label').innerText(), 'Talara');
      await page.reload();
      await page.waitForSelector('[data-loaded="true"]');
      assert.equal(await page.getByLabel('Provincia', { exact: true }).inputValue(), 'talara');
      await page.getByLabel('Provincia', { exact: true }).selectOption('region');
      await page.getByLabel('Imagen anterior', { exact: true }).click();
      assert.equal(await page.locator('#current-time').innerText(), '13:50');
      await page.getByLabel('Elegir imagen del historial de ejemplo').focus();
      await page.keyboard.press('Home');
      assert.equal(await page.locator('#current-time').innerText(), '13:00');
      await page.getByLabel('Imagen siguiente', { exact: true }).click();
      assert.equal(await page.locator('#current-time').innerText(), '13:10');
      await page.getByRole('button', { name: 'Ir a la última imagen' }).click();
      await page.getByLabel('Velocidad', { exact: true }).selectOption('2');
      await page.getByRole('button', { name: 'Reproducir' }).click();
      await page.getByRole('button', { name: 'Pausar' }).click();
      await page.getByRole('button', { name: 'Ir a la última imagen' }).click();
      assert.equal(await page.locator('#current-time').innerText(), '14:00');
      await page.getByRole('button', { name: 'Ver imágenes reales' }).click();
      assert.equal(await page.locator('#current-time').innerText(), 'Sin datos');
      assert.equal(await page.locator('.leaflet-demo-pane img').count(), 0);
      assert(!(await page.locator('#demo-history').isVisible()));
      await context.setOffline(true);
      await page.locator('#network-note').waitFor({ state: 'visible' });
      assert(await page.locator('[data-loaded="true"]').isVisible());
      await page.getByRole('button', { name: 'Ver modo demo' }).click();
      await context.setOffline(false);

      await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
      const violations = await page.evaluate(async () => (await window.axe.run({
        runOnly: { type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa'] },
      })).violations.map(({ id, nodes }) => ({ id, targets: nodes.map((node) => node.target) })));
      assert.deepEqual(violations, [], 'Axe WCAG A/AA debe pasar en móvil');
      await page.addStyleTag({ content: 'html { font-size: 200% }' });
      assert(await page.evaluate(() =>
        document.documentElement.scrollWidth === document.documentElement.clientWidth
      ), 'Zoom de texto al 200% causa desbordamiento horizontal');
      await page.screenshot({ path: fileURLToPath(new URL('Visor 360 texto 200.png', screenshots)), fullPage: true });
    }
    assert.deepEqual(exceptions, []);
    assert.deepEqual(external, []);
    results.push({ width, ...metrics });
    await context.close();
  }
  const designPage = await browser.newPage({ viewport: { width: 1100, height: 440 } });
  const designFile = new URL('Diseño/Propuestas de marca.html', pathToFileURL(root.replaceAll('\\', '/') + '/'));
  await designPage.goto(designFile.href);
  await designPage.locator('main').screenshot({ path: fileURLToPath(new URL('../../Diseño/Propuestas de marca.png', import.meta.url)) });
  await designPage.close();

  const mapBytes = await readFile(new URL('../dist/mapa-piura.geojson', import.meta.url));
  const compressed = gzipSync(mapBytes);
  assert(compressed.length <= 200_000);
  const report = JSON.stringify({
    results, mapBytes: mapBytes.length, mapGzip: compressed.length,
    mobile: { keyboard: 'pass', touch: 'pass', text200Percent: 'pass', axeViolations: 0, offline: 'pass' },
  }, null, 2);
  await writeFile(new URL('Resultados.json', screenshots), report + '\n');
  console.log(report);
} finally {
  await browser?.close();
  await new Promise((resolve, reject) => server.httpServer.close((error) => error ? reject(error) : resolve()));
}
