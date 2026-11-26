import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { createServer as viteServer } from 'vite';
import { openMetal } from './metal-process.js';
import { structuralCheck } from './structural-check.js';

const root = fileURLToPath(new URL('../../', import.meta.url)).replace(/\/$/, '');
const studio = fileURLToPath(new URL('../', import.meta.url));
const metal = await openMetal(root);
const vite = await viteServer({ root: studio, server: { middlewareMode: true, hmr: false }, appType: 'mpa' });
const previews = new Map();
let checking = false;
const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1:5192');
  if (url.pathname === '/api/live/check') {
    const step = url.searchParams.get('step');
    if (req.method !== 'POST' || !previews.has(step)) {
      res.writeHead(400).end('Preview this edit before running the structural check.');
      return;
    }
    if (checking) {
      res.writeHead(409).end('A structural check is already running.');
      return;
    }
    checking = true;
    try {
      const edited = previews.get(step);
      const original = previews.get('0') ?? (await metal.edit(0, 'sparse')).stl;
      previews.set('0', original);
      const result = await structuralCheck(root, original, edited);
      res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(result));
    } catch (error) {
      console.error(error);
      res.writeHead(500).end('Structural check failed. See the native server log.');
    } finally {
      checking = false;
    }
    return;
  }
  if (url.pathname !== '/api/live/edit') {
    vite.middlewares(req, res, () => res.writeHead(404).end());
    return;
  }
  const step = url.searchParams.get('step');
  const mode = url.searchParams.get('mode') ?? 'sparse';
  if (req.method !== 'GET' || !/^(?:[0-9]|1[0-6])$/.test(step) || !['sparse', 'dense'].includes(mode)) {
    res.writeHead(400).end('Invalid edit request.');
    return;
  }
  try {
    const { metrics, stl } = await metal.edit(step, mode);
    previews.set(step, stl);
    res.writeHead(200, {
      'Content-Type': 'model/stl',
      'Content-Length': stl.length,
      'Cache-Control': 'no-store',
      'X-Metal-Metrics': JSON.stringify(metrics),
    }).end(stl);
  } catch (error) {
    res.writeHead(500).end(error.message);
  }
});
server.listen(5192, '127.0.0.1', () => console.log('Live Metal Part Studio at http://127.0.0.1:5192/live.html'));
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, async () => {
    server.close();
    metal.close();
    await vite.close();
  });
}
