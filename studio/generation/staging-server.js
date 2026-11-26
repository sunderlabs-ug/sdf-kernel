import { createServer } from 'node:http';
import { loadStudy } from '../mcp/study.js';
import { serveStudy } from '../mcp/study-http.js';
import { readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';
import { cdpFacilitator, registerBazaar } from './bazaar.js';
import { cloudJobs } from './cloud-jobs.js';
import { createPaymentHandler } from './payment.js';
import { stagingBaseAmount } from './payment-networks.js';
import { generationPath, handleGenerations } from './routes.js';

const env = process.env;
const study = await loadStudy();
const port = Number(env.PORT ?? 8080);
const origin = new URL(env.STUDIO_TEST_ORIGIN ?? `http://127.0.0.1:${port}`);
const directory = join(tmpdir(), 'studio-jobs');
if (env.K_SERVICE && (origin.protocol !== 'https:' || !env.STUDIO_TEST_BUCKET)) {
  throw new Error('Cloud Run staging requires an HTTPS origin and a private job bucket.');
}
if (!env.STUDIO_BASE_TEST_PAYEE) throw new Error('Set a Base Sepolia test recipient.');
if (Boolean(env.CDP_API_KEY_ID) !== Boolean(env.CDP_API_KEY_SECRET)) {
  throw new Error('Set both Coinbase CDP API credentials to enable CDP settlement.');
}
const facilitator = env.CDP_API_KEY_ID
  ? cdpFacilitator(env.CDP_API_KEY_ID, env.CDP_API_KEY_SECRET)
  : undefined;
const store = env.STUDIO_TEST_BUCKET ? cloudJobs(env.STUDIO_TEST_BUCKET) : undefined;
const payment = createPaymentHandler({
  basePayTo: env.STUDIO_BASE_TEST_PAYEE,
  baseAmount: stagingBaseAmount,
  facilitator, discovery: registerBazaar, store,
}, directory);
const generations = handleGenerations({ payment, directory, store });
const types = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.wasm': 'application/wasm',
  '.woff2': 'font/woff2',
};

createServer(async (req, res) => {
  try {
    const url = new URL(req.url, origin);
    if (url.origin !== origin.origin) return res.writeHead(400).end();
    const path = url.pathname;
    if (path === generationPath || path.startsWith(generationPath + '/')) {
      return await generations(req, res, url);
    }
    if (serveStudy(req, res, url, study)) return;
    if (req.method !== 'GET') return res.writeHead(405).end();
    const asset = path === '/' ? '/index.html' : path;
    if (asset !== '/index.html' && asset !== '/parts/lower-leg-v3.stl' &&
        asset !== '/parts/LICENSE' && !/^\/assets\/[\w.-]+\.(js|css|wasm)$/.test(asset) && !/^\/fonts\/[\w-]+\.(woff2|txt)$/.test(asset)) {
      return res.writeHead(404).end();
    }
    const type = types[extname(asset)] ?? (asset.endsWith('.stl') ? 'model/stl' : 'text/plain');
    const bytes = await readFile(new URL('../dist' + asset, import.meta.url));
    res.writeHead(200, { 'Content-Type': type, 'X-Content-Type-Options': 'nosniff' });
    res.end(bytes);
  } catch (error) {
    if (res.headersSent) return res.destroy();
    if (error.code === 'ENOENT') return res.writeHead(404).end();
    console.error(error.message);
    res.writeHead(500).end();
  }
}).listen(port, '0.0.0.0', () => console.log(`Staging Studio at ${origin.origin}`));
