import { inputSchema } from './geometry.js';
import { jobIdPattern } from '../src/study-designs.js';
import { describeJob, readJob } from './jobs.js';

const jobPath = new RegExp('^/api/generations/(' + jobIdPattern + ')(/part[.]stl)?$');
export const generationPath = '/api/generations';

function json(res, status, body, headers) {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff', ...headers,
  });
  res.end(JSON.stringify(body ?? {}));
}

export function handleGenerations({ payment, directory, store }) {
  return async (req, res, url) => {
    if (url.pathname === generationPath) {
      if (req.method !== 'POST') return json(res, 405, { error: 'Use POST to generate a part.' }, { Allow: 'POST' });
      if (!payment) return json(res, 503, { error: 'Testnet payments are disabled. Set STUDIO_TEST_PAYEE or STUDIO_BASE_TEST_PAYEE.' });
      if (req.headers['content-type']?.split(';')[0] !== 'application/json') {
        return json(res, 415, { error: 'Send an application/json body.' });
      }
      let raw = '';
      for await (const chunk of req) {
        raw += chunk.toString();
        if (raw.length > 4096) return json(res, 413, { error: 'Request body is too large.' });
      }
      let body;
      try { body = JSON.parse(raw); }
      catch { return json(res, 400, { error: 'Invalid JSON.' }); }
      const input = inputSchema.safeParse(body);
      if (!input.success) return json(res, 400, { error: 'Use a diameter of 0.5 to 10 mm in 0.5 mm steps and a station of 28, 36, or 44 mm.' });
      const result = await payment(req, url, input.data);
      return json(res, result.status, result.body, result.headers);
    }

    const match = jobPath.exec(url.pathname);
    if (!match) return json(res, 404, { error: 'Generation not found.' });
    if (req.method !== 'GET') return json(res, 405, { error: 'Use GET to read a generation.' }, { Allow: 'GET' });
    const [, id, isSTL] = match;
    const name = isSTL ? 'part.stl' : 'report.json';
    const bytes = await (store ? store.read(id, name) : readJob(id, name, directory));
    if (!isSTL) return json(res, 200, describeJob(JSON.parse(bytes), url.origin));
    res.writeHead(200, { 'Content-Type': 'model/stl', 'X-Content-Type-Options': 'nosniff' });
    res.end(bytes);
  };
}
