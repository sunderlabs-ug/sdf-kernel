import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname } from 'node:path';
import { pathToFileURL } from 'node:url';
import { NodeStreamableHTTPServerTransport } from '@modelcontextprotocol/node';
import { loadStudy } from './study.js';
import { serveStudy } from './study-http.js';
import { createMcpServer } from './tools.js';
import { loadWidgetStyles } from './widget-styles.js';
import { handleGenerations, generationPath } from '../generation/routes.js';

async function loadPayments({ payTo, basePayTo }, directory) {
  if (!payTo && !basePayTo) return;
  const { createPaymentHandler } = await import('../generation/payment.js');
  return createPaymentHandler({ payTo, basePayTo }, directory);
}

const contentTypes = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.wasm': 'application/wasm',
  '.stl': 'model/stl',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
};
const isLoopback = hostname => hostname === '127.0.0.1' || hostname === 'localhost';

function reply(res, status, body, type = 'text/plain; charset=utf-8') {
  res.writeHead(status, { 'Content-Type': type, 'X-Content-Type-Options': 'nosniff' });
  res.end(body);
}

export async function startServer(port = 3001, { payTo, basePayTo, directory } = {}) {
  const [study, markup, script, styles, payment] = await Promise.all([
    loadStudy(),
    readFile(new URL('./widget.html', import.meta.url), 'utf8'),
    readFile(new URL('./dist/widget.mjs', import.meta.url), 'utf8'),
    loadWidgetStyles(),
    loadPayments({ payTo, basePayTo }, directory),
  ]);
  const html = markup.replace('<!--styles-->', () => `<style>${styles}</style>`)
    .replace('<!--module-->', () => `<script type="module">${script.replace(/<\/script/gi, '<\\/script')}</script>`);
  const generations = handleGenerations({ payment, directory });
  const server = createServer(async (req, res) => {
    try {
      const studio = `http://127.0.0.1:${server.address().port}/`;
      const url = new URL(req.url, studio);
      if (url.origin !== new URL(studio).origin) return reply(res, 400, 'Invalid URL.');
      if (!isLoopback(new URL(`http://${req.headers.host}`).hostname)) {
        return reply(res, 403, 'Loopback host required.');
      }
      const { origin } = req.headers;
      if (origin) {
        const address = new URL(origin);
        if (!isLoopback(address.hostname) || address.protocol !== 'http:') {
          return reply(res, 403, 'Loopback origin required.');
        }
        res.setHeader('Access-Control-Allow-Origin', origin);
        res.setHeader('Vary', 'Origin');
      }

      if (url.pathname === generationPath || url.pathname.startsWith(generationPath + '/')) {
        return await generations(req, res, url);
      }

      if (url.pathname === '/mcp') {
        if (req.method === 'OPTIONS') {
          res.writeHead(204, {
            'Access-Control-Allow-Methods': 'POST, OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type, Accept, MCP-Protocol-Version',
          });
          return res.end();
        }
        if (req.method !== 'POST') {
          res.setHeader('Allow', 'POST, OPTIONS');
          return reply(res, 405, 'Method not allowed.');
        }
        const mcp = createMcpServer(study, html, studio, directory);
        const transport = new NodeStreamableHTTPServerTransport({ sessionIdGenerator: undefined });
        res.once('close', () => void mcp.close().catch(console.error));
        await mcp.connect(transport);
        return await transport.handleRequest(req, res);
      }

      if (serveStudy(req, res, url, study)) return;
      if (req.method !== 'GET') return reply(res, 405, 'Method not allowed.');
      const path = url.pathname === '/' ? '/index.html' : url.pathname;
      if (path !== '/index.html' && path !== '/parts/lower-leg-v3.stl' &&
          !/^\/assets\/[\w.-]+\.(js|css|wasm)$/.test(path) && !/^\/fonts\/[\w-]+\.(woff2|txt)$/.test(path)) {
        return reply(res, 404, 'Resource not found.');
      }
      const bytes = await readFile(new URL(`../dist${path}`, import.meta.url));
      return reply(res, 200, bytes, contentTypes[extname(path)]);
    } catch (error) {
      if (!res.headersSent) {
        if (error.code === 'ENOENT') return reply(res, 404, 'Resource not found.');
        if (error instanceof TypeError && error.code === 'ERR_INVALID_URL') return reply(res, 400, 'Invalid URL.');
        console.error(error);
        return reply(res, 500, 'Part Studio request failed.');
      }
      res.destroy();
    }
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', resolve);
  });
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const server = await startServer(3001, {
    payTo: process.env.STUDIO_TEST_PAYEE,
    basePayTo: process.env.STUDIO_BASE_TEST_PAYEE,
  });
  const port = server.address().port;
  console.log(`Part Studio at http://127.0.0.1:${port}/ · MCP endpoint /mcp`);
}
