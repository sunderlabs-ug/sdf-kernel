import { readFile, writeFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { encodeSTL } from './lib/stl.js';

const output = new URL('../out/gait-fea/', import.meta.url);
const source = JSON.parse(await readFile(new URL('source.json', output)));
const engine = await Module();
engine.setup();

const organic = process.argv.includes('--organic');
// --control warps the uncut source: the depth-only control for each depth gain.
const control = process.argv.includes('--control');
const stations = organic ? [22, 34, 47, 62, 75, 93, 106, 122] : [23, 33, 46, 60, 74, 88, 102, 116];
const halfWeb = x => Math.max(1.25, 8 - 0.061 * x);
const smoothstep = t => {
  const u = Math.min(1, Math.max(0, t));
  return u * u * (3 - 2 * u);
};

const original = new engine.Manifold(new engine.Mesh({
  numProp: 3,
  vertProperties: Float32Array.from(source.vertices),
  triVerts: Uint32Array.from(source.faces),
}));

function windowContour(index) {
  const [a, b, c] = stations.slice(index, index + 3);
  const sign = index % 2 ? -1 : 1;
  const vertices = [[a, sign * halfWeb(a)], [b, -sign * halfWeb(b)], [c, sign * halfWeb(c)]];
  const points = [];
  for (let edge = 0; edge < vertices.length; edge++) {
    const [x0, y0] = vertices[edge];
    const [x1, y1] = vertices[(edge + 1) % vertices.length];
    const station = index + (edge === 1 ? 1 : 0);
    const bow = organic ? 1.9 - 0.19 * station : 0.35;
    let bend = organic ? -0.65 * sign : 0;
    if (edge < 2) bend = bow * sign * (edge === 0 ? 1 : -1);
    for (let sample = 0; sample < 16; sample++) {
      const t = sample / 16;
      points.push([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + bend * Math.sin(Math.PI * t)]);
    }
  }
  // CrossSection expects positively oriented outer contours.
  return sign > 0 ? points : points.reverse();
}

const cutters = Array.from({ length: stations.length - 2 }, (_, index) => {
  const contour = new engine.CrossSection([windowContour(index)]);
  const rounding = organic ? Math.max(0.35, 1.58 - index * 0.25) : 0.56;
  const inset = contour.offset(-0.74 - rounding, 'Round');
  // Round the tapered ends and leave material between adjacent openings.
  const window = inset.offset(rounding, 'Round', 2, organic ? 40 : 28);
  const tool = window.extrude(18, 2, 0, [1, 1], true);
  contour.delete();
  inset.delete();
  window.delete();
  return tool;
});
const cut = engine.Manifold.union(cutters);
const skeleton = original.subtract(cut);
const simplified = skeleton.simplify(0.002);
const refined = simplified.refineToLength(2.0);
const newOpenings = skeleton.genus() - original.genus();
try {
  if (skeleton.status() !== 'NoError' || newOpenings !== cutters.length) {
    throw new Error(`Expected ${cutters.length} openings, got ${newOpenings} (${skeleton.status()}).`);
  }
  for (const input of process.argv.slice(2).filter(arg => !arg.startsWith('--'))) {
    const depth = Number(input);
    if (!Number.isInteger(depth) || depth < 0 || depth > 160) throw new Error('Depth gain must use per-mille units.');
    const variant = `topology-open-span-${control ? 'control-' : ''}${organic ? 'organic-' : ''}${depth}`;
    const warped = (control ? original : refined).warp(vertex => {
      const x = vertex[0];
      const blend = smoothstep((x - 15) / 14) * smoothstep((144 - x) / 30);
      // Help the knee-side span carry bending and taper back into the stock mounts.
      const proximal = 1 - 0.55 * smoothstep((x - 43) / 77);
      vertex[2] *= 1 + depth / 1000 * blend * proximal;
      if (organic) {
        const profile = 0.022 * Math.sin((x - 22) / 14) + 0.012 * Math.sin((x - 40) / 8.5);
        vertex[1] *= 1 + blend * profile;
      }
    });
    const edited = warped.simplify(0.002);
    warped.delete();
    const pieces = edited.decompose();
    const count = pieces.length;
    for (const piece of pieces) piece.delete();
    if (edited.status() !== 'NoError' || count !== 1 || edited.genus() !== (control ? original : skeleton).genus()) {
      throw new Error(`Invalid edited solid: ${variant}`);
    }
    const mesh = edited.getMesh();
    const stl = encodeSTL(mesh.vertProperties, mesh.triVerts, 'Solo12 open truss span, dimensions in mm');
    const volume = edited.volume();
    const outside = edited.subtract(original);
    // Material outside the source solid: zero means the design stays in the original envelope.
    const addedVolumeMm3 = outside.volume();
    outside.delete();
    const record = {
      volume, newOpenings: control ? 0 : newOpenings, peakDepthGain: depth / 1000,
      removedVolumeMm3: source.volume - volume, addedVolumeMm3,
    };
    await writeFile(new URL(`${variant}.json`, output), JSON.stringify(record, null, 2) + '\n');
    await writeFile(new URL(`solo12-gait-${variant}.stl`, output), stl);
    edited.delete();
    console.log(variant, record);
  }
} finally {
  for (const object of [original, cut, skeleton, simplified, refined, ...cutters]) object.delete();
}
