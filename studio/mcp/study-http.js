import { review, variants } from './study.js';

export function serveStudy(req, res, url, study) {
  const { pathname } = url;
  if (pathname !== '/api/study' && !pathname.startsWith('/study/')) return false;
  if (req.method !== 'GET') {
    res.writeHead(405, { Allow: 'GET' }).end();
    return true;
  }
  if (pathname === '/api/study') {
    const design = url.searchParams.get('design') || 'source';
    if (!variants.includes(design)) {
      res.writeHead(400).end('Unknown design.');
    } else {
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'X-Content-Type-Options': 'nosniff' })
        .end(JSON.stringify(review(study, design, url.origin)));
    }
  } else {
    const asset = study.assets.get(pathname);
    if (!asset) res.writeHead(404).end();
    else res.writeHead(200, { 'Content-Type': 'model/stl', 'X-Content-Type-Options': 'nosniff' }).end(asset);
  }
  return true;
}
