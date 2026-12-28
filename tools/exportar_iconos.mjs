import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({
  executablePath: process.env.PIURA_BROWSER ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
});
const icons = new URL('../public/icons/', import.meta.url);
try {
  for (const [source, name, size] of [
    ['logo.svg', 'icono-192.png', 192],
    ['logo.svg', 'icono-512.png', 512],
    ['logo-maskable.svg', 'icono-maskable-512.png', 512],
  ]) {
    const page = await browser.newPage({ viewport: { width: size, height: size }, deviceScaleFactor: 1 });
    const svg = await readFile(new URL(source, icons));
    await page.setContent(`<body style="margin:0"><img width="${size}" height="${size}" alt="" src="data:image/svg+xml;base64,${svg.toString('base64')}"></body>`);
    await page.locator('img').evaluate((image) => image.decode());
    await page.screenshot({ path: fileURLToPath(new URL(name, icons)), omitBackground: true });
    await page.close();
  }
} finally {
  await browser.close();
}
