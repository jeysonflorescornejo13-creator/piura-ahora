import { resolve } from 'node:path';
import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  build: { rolldownOptions: { input: {
    observaciones: resolve('index.html'), laboratorio: resolve('laboratorio.html'),
  } } },
});
