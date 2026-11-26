import { readFile, writeFile } from 'node:fs/promises';
import Module from '../studio/node_modules/manifold-3d/manifold.js';
import { encodeSTL } from '../studio/generation/stl.js';

const output = new URL('../out/gait-fea/', import.meta.url);
const read = async name => JSON.parse(await readFile(new URL(name, output), 'utf8'));
const variant = process.argv[2] ?? 'topology';
if (!['topology', 'topology-matched', 'topology-trimmed', 'topology-gait', 'topology-torsion', 'topology-organic'].includes(variant)) {
  throw new Error('Unknown topology study.');
}
const source = await read('source.json');
const mask = await read(`${variant}-mask.json`);
const engine = await Module();
engine.setup();

const original = new engine.Manifold(new engine.Mesh({
  numProp: 3,
  vertProperties: Float32Array.from(source.vertices),
  triVerts: Uint32Array.from(source.faces),
}));

const step = mask.step_mm;
const [originX, originY] = mask.origin_xy_mm;
const squares = mask.columns.map(([i, j]) => {
  const x = originX + i * step;
  const y = originY + j * step;
  return [[x, y], [x + step, y], [x + step, y + step], [x, y + step]];
});
const outline = new engine.CrossSection(squares);
const radius = variant === 'topology-organic' ? 0.65 : 0.35;
const inset = outline.offset(-radius, 'Round');
const rounded = inset.offset(radius, 'Round', 2, variant === 'topology-organic' ? 32 : 24);
const cut = rounded.extrude(48, 0, 0, [1, 1], true);
const edited = original.subtract(cut);
try {
  const pieces = edited.decompose();
  const componentCount = pieces.length;
  for (const piece of pieces) piece.delete();
  const volume = edited.volume();
  const newHoles = edited.genus() - original.genus();
  if (edited.status() !== 'NoError' || volume >= source.volume || componentCount !== 1 || newHoles < 1) {
    throw new Error('The cut must leave one closed solid with at least one new opening.');
  }
  const mesh = edited.getMesh();
  const result = {
    volume, newHoles, removedVolumeMm3: source.volume - volume, outline: rounded.toPolygons(),
    vertices: Array.from(mesh.vertProperties), faces: Array.from(mesh.triVerts),
  };
  const stl = encodeSTL(mesh.vertProperties, mesh.triVerts, 'Sunderlabs Solo12 gait topology study, dimensions in mm');
  await writeFile(new URL(`${variant}.json`, output), JSON.stringify(result));
  await writeFile(new URL(`solo12-gait-${variant}.stl`, output), stl);
  console.log(JSON.stringify({ volume, newHoles, removedVolumeMm3: result.removedVolumeMm3 }));
} finally {
  for (const object of [edited, cut, rounded, inset, outline, original]) object.delete();
}
