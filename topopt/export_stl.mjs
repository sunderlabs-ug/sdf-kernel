// Mesh an optimised density field with Manifold's levelSet and write an STL.
// Usage (repository root): node topopt/export_stl.mjs PROBLEM
// Reads out/topopt/PROBLEM-field.{f32,json}, writes out/topopt/PROBLEM.stl and
// prints status, genus, body and sealed-cavity counts and volume. It fails
// unless the field meshes to exactly one solid body.
// The field is voxel-centred (see export_field in topopt/run.py).
import { readFile, writeFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { encodeSTL } from '../study/lib/stl.js';

const name = process.argv[2];
if (!name) throw new Error('Usage: node topopt/export_stl.mjs PROBLEM');
const output = new URL('../out/topopt/', import.meta.url);
const header = JSON.parse(await readFile(new URL(`${name}-field.json`, output), 'utf8'));
const raw = await readFile(new URL(`${name}-field.f32`, output));
const field = new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
const [nx, ny, nz] = header.shape;
if (field.length !== nx * ny * nz) throw new Error(`Field has ${field.length} values, header says ${nx * ny * nz}.`);
const [ox, oy, oz] = header.origin;
const h = header.voxel_mm;

const at = (i, j, k) => field[i + nx * (j + ny * k)];
function sample([x, y, z]) {
  const fx = Math.min(Math.max((x - ox) / h, 0), nx - 1.000001);
  const fy = Math.min(Math.max((y - oy) / h, 0), ny - 1.000001);
  const fz = Math.min(Math.max((z - oz) / h, 0), nz - 1.000001);
  const i = Math.floor(fx), j = Math.floor(fy), k = Math.floor(fz);
  const u = fx - i, v = fy - j, w = fz - k;
  const lerp = (a, b, t) => a + (b - a) * t;
  const plane = kk => lerp(
    lerp(at(i, j, kk), at(i + 1, j, kk), u),
    lerp(at(i, j + 1, kk), at(i + 1, j + 1, kk), u), v);
  return lerp(plane(k), plane(k + 1), w);
}

const engine = await Module();
engine.setup();
const bounds = { min: [ox, oy, oz], max: [ox + (nx - 1) * h, oy + (ny - 1) * h, oz + (nz - 1) * h] };
const start = performance.now();
const surface = engine.Manifold.levelSet(sample, bounds, h, 0, h * 1e-3);
const meshed = surface.simplify(h * 1e-3);  // collapses the zero-area slivers marching leaves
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
  await writeFile(new URL(`${name}.stl`, output), encodeSTL(positions, indices, header.title));
  const box = meshed.boundingBox();
  console.log(JSON.stringify({
    problem: name, status: meshed.status(), bodies: 1, sealed_cavities: kept.length - 1,
    specks_dropped: shells.length - kept.length,
    specks_mm3: shells.reduce((sum, shell) => sum + shell.volume(), 0) - kept.reduce((sum, shell) => sum + shell.volume(), 0),
    genus: bodies[0].genus(),
    volume_mm3: kept.reduce((sum, shell) => sum + shell.volume(), 0), triangles: indices.length / 3,
    bounding_box_mm: [box.min, box.max], seconds: (performance.now() - start) / 1000,
  }));
} finally {
  for (const shell of shells) shell.delete();
  meshed.delete();
}
