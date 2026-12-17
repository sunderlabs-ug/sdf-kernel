// Mesh an optimised density field with marching tetrahedra and write an STL.
// Usage (repository root): node topopt/export_stl.mjs PROBLEM
// Reads out/topopt/PROBLEM-field.{f32,json}, writes out/topopt/PROBLEM.stl and
// prints status, genus, body and sealed-cavity counts and volume. It fails
// unless the field meshes to exactly one solid body.
// The field is voxel-centred (see export_field in topopt/run.py).
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { contour } from './contour.mjs';
import { encodeCheckedSTL } from '../study/lib/stl.js';

const name = process.argv[2];
if (!name) throw new Error('Usage: node topopt/export_stl.mjs PROBLEM');
const output = new URL('../out/topopt/', import.meta.url);
const report = JSON.parse(await readFile(new URL(`${name}.json`, output), 'utf8'));
const metadata = await readFile(new URL(`${name}-field.json`, output));
const header = JSON.parse(metadata);
const digest = data => createHash('sha256').update(data).digest('hex');
const raw = await readFile(new URL(`${name}-field.f32`, output));
for (const source of ['export_stl.mjs', 'contour.mjs', '../study/lib/stl.js', '../study/lib/surface.js', '../package-lock.json']) {
  const actual = digest(await readFile(new URL(source, import.meta.url)));
  if (report.definition?.sources?.[source] !== actual) {
    throw new Error(JSON.stringify({error: 'stale_exporter', problem: name, source}));
  }
}
if (!/^[a-f0-9]{64}$/.test(report.revision) || report.revision !== header.revision ||
    report.problem !== name || digest(metadata) !== report.artifacts['-field.json'] ||
    digest(raw) !== header.field_sha256 || header.field_sha256 !== report.artifacts['-field.f32']) {
  throw new Error(JSON.stringify({error: 'field_revision_mismatch', problem: name}));
}
if (raw.byteLength % 4) throw new Error('Incomplete float32 density field.');
const field = new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
const h = header.voxel_mm;
const engine = await Module();
engine.setup();
const start = performance.now();
const surface = new engine.Manifold(new engine.Mesh(contour(field, header)));
const meshed = surface.simplify(h * 1e-3);
surface.delete();
// decompose() returns each closed shell: solid bodies have positive volume,
// sealed internal cavities negative volume. Shells under half a voxel
// (islands of a single near-threshold voxel) are dropped and reported.
const shells = meshed.decompose();
try {
  if (meshed.status() !== 'NoError') throw new Error(`Manifold status ${meshed.status()}.`);
  const kept = shells.filter(shell => Math.abs(shell.volume()) >= 0.5 * h ** 3);
  const bodies = kept.filter(shell => shell.volume() > 0);
  if (bodies.length !== 1) {
    throw new Error(`Expected one solid body, found ${bodies.length}: ${bodies.map(b => b.volume().toPrecision(3))} mm3.`);
  }
  const meshes = kept.map(shell => shell.getMesh());
  const positions = Float32Array.from(meshes.flatMap(mesh => Array.from(mesh.vertProperties)));
  let base = 0;
  const indices = Uint32Array.from(meshes.flatMap(mesh => {
    const shifted = Array.from(mesh.triVerts, index => index + base);
    base += mesh.vertProperties.length / 3;
    return shifted;
  }));
  const bytes = encodeCheckedSTL(positions, indices, `sdf-kernel ${header.revision}`);
  await writeFile(new URL(`${name}.stl`, output), bytes);
  const box = meshed.boundingBox();
  const evidence = {
    revision: header.revision, field_sha256: header.field_sha256, stl_sha256: digest(bytes),
    problem: name, status: meshed.status(), bodies: 1, sealed_cavities: kept.length - 1,
    specks_dropped: shells.length - kept.length,
    specks_mm3: shells.reduce((sum, shell) => sum + shell.volume(), 0) - kept.reduce((sum, shell) => sum + shell.volume(), 0),
    genus: bodies[0].genus(),
    volume_mm3: kept.reduce((sum, shell) => sum + shell.volume(), 0), triangles: indices.length / 3,
    bounding_box_mm: [box.min, box.max], seconds: (performance.now() - start) / 1000,
  };
  await writeFile(new URL(`${name}-stl.json`, output), JSON.stringify(evidence, null, 2) + '\n');
  console.log(JSON.stringify(evidence));
} finally {
  for (const shell of shells) shell.delete();
  meshed.delete();
}
