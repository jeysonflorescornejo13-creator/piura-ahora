import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import policy from './politica-estimaciones.json' with { type: 'json' };

function localObservations(): Plugin {
  const storage = resolve('.observaciones');
  async function serve(request: IncomingMessage, response: ServerResponse, next: () => void) {
    const path = request.url?.split('?')[0] ?? '';
    let directory = storage;
    let relative: string;
    if (path.startsWith('/observaciones/')) {
      relative = path.slice('/observaciones/'.length);
    } else if (path === '/avisos.json') {
      directory = resolve('.avisos');
      relative = 'avisos.json';
    } else if (path.startsWith('/estimaciones/')) {
      const match = /^\/estimaciones\/(archive|local)\/(.+)$/.exec(path);
      if (process.env.PIURA_LAB !== '1' || !match
          || !['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(request.socket.remoteAddress ?? '')) {
        response.writeHead(404, { 'Cache-Control': 'no-store' }).end();
        return;
      }
      if (!policy.allowed_modes.includes(match[1])) {
        if (match[2] !== 'manifest.json' || (request.method !== 'GET' && request.method !== 'HEAD')) {
          response.writeHead(404, { 'Cache-Control': 'no-store' }).end();
          return;
        }
        const checked = new Date().toISOString();
        response.writeHead(200, {
          'Content-Type': 'application/json; charset=utf-8',
          'Cache-Control': 'no-store',
          'X-Content-Type-Options': 'nosniff',
        });
        response.end(request.method === 'HEAD' ? undefined : JSON.stringify({
          schema_version: 1, scope: 'local_experiment', mode: match[1], status: 'suspended',
          issued_at: checked, computed_at: checked, algorithm_version: 'ir-farneback-utm17s-v1',
          reason: policy.reason, frames: [],
        }));
        return;
      }
      directory = resolve('.estimaciones', match[1]);
      relative = match[2];
    } else return next();
    const manifest = relative.endsWith('.json');
    if ((relative !== 'manifest.json' && path !== '/avisos.json' && !/^frames\/[a-f0-9]{64}\.png$/.test(relative))
        || (request.method !== 'GET' && request.method !== 'HEAD')) {
      response.writeHead(404).end();
      return;
    }
    const file = resolve(directory, relative);
    try {
      const info = await stat(file);
      if (!info.isFile() || info.size > (manifest ? 100_000 : 250_000)) {
        response.writeHead(404).end();
        return;
      }
      response.setHeader('Content-Type', manifest ? 'application/json; charset=utf-8' : 'image/png');
      // El manifiesto puede cambiar entre stat y open. No reutilizar su longitud anterior.
      if (!manifest) response.setHeader('Content-Length', info.size);
      response.setHeader('Cache-Control', manifest ? 'no-store' : 'public, max-age=86400, immutable');
      response.setHeader('X-Content-Type-Options', 'nosniff');
      if (request.method === 'HEAD') { response.end(); return; }
      const body = createReadStream(file);
      response.on('close', () => body.destroy());
      body.on('error', () => {
        if (response.headersSent) response.destroy();
        else response.writeHead(404).end();
      });
      body.pipe(response);
    } catch {
      response.writeHead(404, { 'Cache-Control': 'no-store' }).end();
    }
  }
  return {
    name: 'piura-observaciones-locales',
    configureServer(server) { server.middlewares.use(serve); },
    configurePreviewServer(server) { server.middlewares.use(serve); },
  };
}

export default defineConfig(({ mode }) => ({
  base: './',
  plugins: mode === 'publico' ? [] : [localObservations()],
  build: { rolldownOptions: { input: { observaciones: resolve('index.html'), laboratorio: resolve('laboratorio.html') } } },
}));
