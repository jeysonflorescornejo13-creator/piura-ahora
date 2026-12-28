import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import AxeBuilder from 'axe-core';
import { preview } from 'vite';

const folder = new URL('../../Pruebas/Fase 3 avisos/', import.meta.url);
await mkdir(folder, { recursive: true });
const snapshot = JSON.parse(await readFile('.avisos/avisos.json', 'utf8'));
assert.equal(snapshot.region, 'Piura');
assert(snapshot.ravines.notices.length, 'Genera un resumen local con avisos antes de tomar las capturas');
const server = await preview({ preview: { host: '127.0.0.1', port: 0 } });
const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.PIURA_BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
  });
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const checkTime = Date.parse(snapshot.checked_at) + 15_000;
  await page.clock.setFixedTime(checkTime);
  const response = page.waitForResponse((res) => res.url() === origin + '/avisos.json');
  await page.goto(origin + '/?archivo=1');
  assert.equal((await response).status(), 200);
  const nav = page.getByRole('navigation').getByRole('link', { name: 'Lluvia y avisos' });
  await nav.tap();
  const panel = page.locator('#avisos');
  const cards = panel.locator('.notice-card');
  const live = snapshot.ravines.notices.filter((item) => !item.ends_at || Date.parse(item.ends_at) > checkTime);
  await cards.first().waitFor();
  assert.equal(await cards.count(), live.length);
  if (live.some(({ level }) => level === 'rojo')) assert.match(await cards.first().innerText(), /Nivel rojo/);
  if (live.some(({ starts_at }) => starts_at)) assert.match(await panel.innerText(), /Vigencia/);
  const bulletin = live.find(({ number }) => number);
  if (bulletin) assert((await panel.innerText()).includes(`Aviso n.º ${bulletin.number}`));
  assert(await panel.getByRole('link', { name: 'Abrir boletín de quebradas' }).isVisible());
  assert(await panel.getByRole('link', { name: 'Abrir avisos meteorológicos' }).isVisible());
  for (const width of [320, 360, 390, 768]) {
    await page.setViewportSize({ width, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => { document.querySelector('#avisos').scrollIntoView({ block: 'start' }); });
  await page.screenshot({ path: fileURLToPath(new URL('Avisos en celular.png', folder)) });
  await panel.getByText('Ver distritos', { exact: true }).first().tap();
  assert(await panel.locator('details[open] li').first().isVisible());
  assert((await panel.locator('details[open] li').first().innerText()).includes(':'));
  await panel.locator('details[open]').screenshot({ path: fileURLToPath(new URL('Distritos en celular.png', folder)) });
  await page.addScriptTag({ content: AxeBuilder.source });
  const axe = await page.evaluate(() => window.axe.run(document.querySelector('#avisos')));
  assert.deepEqual(axe.violations.map((violation) => violation.id), []);

  let variant = 'unavailable';
  await page.route('**/avisos.json', async (route) => {
    if (variant === 'unavailable') return route.fulfill({ status: 503 });
    const scenario = structuredClone(snapshot);
    scenario.checked_at = new Date(checkTime - (variant === 'stale' ? 46 * 60_000 : 1000)).toISOString();
    if (variant === 'expired') for (const item of scenario.ravines.notices) {
      item.starts_at = new Date(checkTime - 120_000).toISOString();
      item.ends_at = new Date(checkTime - 60_000).toISOString();
    }
    return route.fulfill({ json: scenario });
  });
  for (const [name, expected] of [
    ['unavailable', 'No se pudieron verificar los avisos en la app.'],
    ['stale', 'Información sin actualizar.'],
    ['expired', 'La información consultada ya quedó fuera de vigencia.'],
  ]) {
    variant = name;
    await page.goto(`${origin}/?prueba=${name}#avisos`);
    await panel.getByText(expected, { exact: false }).waitFor();
    assert.equal(await cards.count(), 0);
    assert(await panel.getByRole('link', { name: 'Abrir boletín de quebradas' }).isVisible());
  }
  assert.deepEqual(errors, []);
  const result = { checkedAt: snapshot.checked_at, realGroups: live.length, widths: [320, 360, 390, 768],
    unavailableStaleExpired: true, axeViolations: axe.violations.length, pageErrors: errors.length };
  await writeFile(new URL('Prueba visual.json', folder), JSON.stringify(result, null, 2) + '\n');
  console.log(JSON.stringify(result));
} finally {
  await browser?.close();
  await new Promise((resolve) => server.httpServer.close(resolve));
}
