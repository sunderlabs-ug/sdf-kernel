import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  build: {
    target: 'esnext',
    outDir: fileURLToPath(new URL('./dist', import.meta.url)),
    lib: {
      entry: fileURLToPath(new URL('./widget.js', import.meta.url)),
      formats: ['es'],
      fileName: () => 'widget.mjs',
    },
  },
});
