import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { Client, StreamableHTTPClientTransport } from '@modelcontextprotocol/client';
import { startServer } from './server.js';
import { RESOURCE_URI } from './tools.js';

test('MCP review serves the saved study and links to the selected STL', async t => {
  const server = await startServer(0);
  const base = new URL('http://127.0.0.1:' + server.address().port);
  const client = new Client({ name: 'Part Studio test', version: '1.0.0' });
  t.after(async () => {
    await client.close();
    await new Promise(resolve => server.close(resolve));
  });
  await client.connect(new StreamableHTTPClientTransport(new URL('/mcp', base)));

  const { tools } = await client.listTools();
  assert.deepEqual(tools.map(tool => [tool.name, tool._meta.ui.visibility]), [
    ['open_solo12_study', ['model']],
    ['select_solo12_design', ['app']],
    ['generate_solo12_bore', ['app', 'model']],
  ]);

  const { contents: [resource] } = await client.readResource({ uri: RESOURCE_URI });
  assert.match(resource.mimeType, /^text\/html;profile=mcp-app/);
  assert.match(resource.text, /id="design-choice"/);
  assert.match(resource.text, /<script type="module">/);

  const open = await client.callTool({ name: 'open_solo12_study', arguments: {} });
  const review = open.structuredContent;
  assert.equal(review.selected, 'topology-trimmed');
  assert.equal(review.designs.length, 12);
  const passing = review.designs.find(item => item.id === 'topology-volumetric-boundary-pass');
  const failing = review.designs.find(item => item.id === 'topology-volumetric-boundary-fail');
  assert.ok(failing.massSavedG > passing.massSavedG);
  assert.ok(passing.minimumNominalSkinMm >= 0.5);
  assert.ok(failing.minimumNominalSkinMm >= 0.5);
  assert.ok(Math.min(passing.coarseRetainedPct, passing.fineRetainedPct) >= 99.5);
  assert.ok(Math.min(failing.coarseRetainedPct, failing.fineRetainedPct) < 99.5);
  const larger = review.designs.find(item => item.id === 'topology-volumetric-optimized');
  assert.ok(larger.coarseRetainedPct >= 99.5 && larger.fineRetainedPct >= 99.5);
  assert.ok(larger.minimumNominalSkinMm >= 0.5);
  const volumetric = review.designs.find(item => item.id === 'topology-volumetric');
  assert.ok(volumetric.cavityCount > 0);
  assert.ok(larger.massSavedG > volumetric.massSavedG);
  assert.ok(volumetric.minimumNominalSkinMm >= 0.5);
  assert.ok(review.designs.find(item => item.id === 'topology-organic').fineTorsionRetainedPct > 0);
  const webReview = await fetch(new URL('/api/study?design=topology-organic', base));
  assert.equal(webReview.status, 200);
  assert.equal((await webReview.json()).selected, 'topology-organic');
  assert.equal(review.designs.find(item => item.id === 'source').fineRetainedPct, 100);

  const change = await client.callTool({
    name: 'select_solo12_design', arguments: { variant: 'topology-matched' },
  });
  assert.equal(change.structuredContent.selected, 'topology-matched');
  assert.equal(change.structuredContent.revision, review.revision);
  const selected = change.structuredContent.designs.find(item => item.id === 'topology-matched');
  assert.equal(new URL(selected.studioURL).searchParams.get('design'), selected.id);

  const asset = await fetch(new URL('/study/solo12-gait-topology-matched.stl', base));
  assert.equal(asset.status, 200);
  const bytes = Buffer.from(await asset.arrayBuffer());
  assert.ok(bytes.readUInt32LE(80) > 0);
  assert.equal(bytes.length, 84 + bytes.readUInt32LE(80) * 50);

  const blocked = await fetch(new URL('/mcp', base), {
    method: 'OPTIONS', headers: { Origin: 'https://example.com' },
  });
  assert.equal(blocked.status, 403);
});

test('MCP generates an STL and report from live inputs', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'solo12-generation-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const server = await startServer(0, { directory });
  const base = new URL('http://127.0.0.1:' + server.address().port);
  const client = new Client({ name: 'Part Studio test', version: '1.0.0' });
  t.after(async () => {
    await client.close();
    await new Promise(resolve => server.close(resolve));
  });
  await client.connect(new StreamableHTTPClientTransport(new URL('/mcp', base)));

  const input = { diameterMm: 7.5, stationMm: 44 };
  const result = await client.callTool({ name: 'generate_solo12_bore', arguments: input });
  assert.equal(result.isError, undefined);
  const { generation } = result.structuredContent;
  assert.deepEqual(generation.input, input);
  assert.ok(generation.screening.massSavedG > 0);
  assert.ok(generation.screening.stiffnessRetainedPct < 100);
  assert.equal(new URL(generation.studioURL).searchParams.get('job'), generation.id);

  const report = await fetch(generation.reportURL);
  assert.equal(report.status, 200);
  assert.deepEqual(await report.json(), generation);
  const stl = await fetch(generation.stlURL);
  assert.equal(stl.status, 200);
  const bytes = Buffer.from(await stl.arrayBuffer());
  assert.equal(bytes.readUInt32LE(80), generation.triangleCount);
  assert.equal(bytes.length, 84 + generation.triangleCount * 50);
  assert.notDeepEqual(bytes, await readFile(new URL('../public/parts/lower-leg-v3.stl', import.meta.url)));

  const bad = await client.callTool({ name: 'generate_solo12_bore', arguments: { ...input, diameterMm: 7.3 } });
  assert.equal(bad.isError, true);
});
