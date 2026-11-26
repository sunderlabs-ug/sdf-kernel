import { readFile, writeFile } from 'node:fs/promises';
import Module from '../studio/node_modules/manifold-3d/manifold.js';
import { encodeSTL } from '../studio/generation/stl.js';

const output = new URL('../out/gait-fea/', import.meta.url);
const read = async name => JSON.parse(await readFile(new URL(name + '.json', output), 'utf8'));
const variant = process.argv[2] ?? 'topology-volumetric';
if (!/^topology-volumetric(?:-(?:max|wide|low|boundary-[0-9]{2,3}))?$/.test(variant)) throw new Error('Unknown volumetric design.');
const [source, plan] = await Promise.all([read('source'), read(variant + '-mask')]);
const engine = await Module();
engine.setup();
const original = new engine.Manifold(new engine.Mesh({
  numProp: 3,
  vertProperties: Float32Array.from(source.vertices),
  triVerts: Uint32Array.from(source.faces),
}));

const primitives = plan.primitives.map(([center, radii, angle, slope]) => ({
  center, radii, cosine: Math.cos(angle), sine: Math.sin(angle), slope,
}));

function insideDistance([x, y, z]) {
  let distance = Infinity;
  for (const { center: [cx, cy, cz], radii: [rx, ry, rz], cosine, sine, slope } of primitives) {
    const dx = x - cx;
    const dy = y - cy;
    const u = (cosine * dx + sine * dy) / rx;
    const v = (-sine * dx + cosine * dy) / ry;
    const w = (z - cz - slope * u) / rz;
    const next = (Math.hypot(u, v, w) - 1) * rz;
    const h = Math.max(plan.blendMm - Math.abs(distance - next), 0) / plan.blendMm;
    distance = Math.min(distance, next) - h * h * plan.blendMm / 4;
  }
  return -distance;
}

const cavity = engine.Manifold.levelSet(insideDistance, { min: [15, -12, -1.4], max: [140, 12, 1.4] }, 0.16);
const edited = original.subtract(cavity);
try {
  const volume = edited.volume();
  const cavityVolume = cavity.volume();
  const removedVolumeMm3 = source.volume - volume;
  const bounds = cavity.boundingBox();
  const skinMm = 1.5 - Math.max(Math.abs(bounds.min[2]), Math.abs(bounds.max[2]));
  const pieces = cavity.decompose();
  const cavityCount = pieces.length;
  for (const piece of pieces) piece.delete();
  const validCavities = variant === 'topology-volumetric' ? cavityCount === plan.cavities : cavityCount > 0;
  if (cavity.status() !== 'NoError' || edited.status() !== 'NoError' || !validCavities ||
      skinMm < 0.5 || !(cavityVolume > 0) || Math.abs(removedVolumeMm3 - cavityVolume) > 0.001) {
    throw new Error('Expected closed, enclosed cavities with at least 0.5 mm of face stock. ' +
      JSON.stringify({ cavityCount, expected: plan.cavities, skinMm, cavityVolume, removedVolumeMm3 }));
  }
  const mesh = edited.getMesh();
  const removed = cavity.getMesh();
  const stl = encodeSTL(mesh.vertProperties, mesh.triVerts, 'Sunderlabs Solo12 volumetric topology, mm');
  const removedSTL = encodeSTL(removed.vertProperties, removed.triVerts, 'Removed internal volume, mm');
  const record = {
    volume, cavityCount, minNominalSkinMm: skinMm, removedVolumeMm3,
    vertices: Array.from(mesh.vertProperties), faces: Array.from(mesh.triVerts),
  };
  await writeFile(new URL(variant + '.json', output), JSON.stringify(record));
  await writeFile(new URL('solo12-gait-' + variant + '.stl', output), stl);
  await writeFile(new URL('solo12-gait-' + variant + '-cavities.stl', output), removedSTL);
  console.log({ volume, cavityCount, skinMm, removedVolumeMm3 });
} finally {
  for (const mesh of [edited, cavity, original]) mesh.delete();
}
