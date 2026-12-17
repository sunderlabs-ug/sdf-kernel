import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { encodeCheckedSTL } from './lib/stl.js';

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
  const tool = window.extrude(18, 0, 0, [1, 1], true);
  contour.delete();
  inset.delete();
  window.delete();
  return tool;
});
const cut = engine.Manifold.union(cutters);
const refined = original.refineToLength(0.4);

// Measure in the web midplane, both between apertures and to the outside edge.
function minimumRail(warped) {
  const web = warped.slice(0);
  const bounds = engine.CrossSection.square([400, 100], true);
  const exterior = bounds.subtract(web);
  const outside = exterior.extrude(2, 0, 0, [1, 1], true);
  let gap = 20;
  for (const [i, tool] of cutters.entries()) {
    gap = Math.min(gap, tool.minGap(outside, gap));
    for (const other of cutters.slice(0, i)) gap = Math.min(gap, tool.minGap(other, gap));
  }
  for (const object of [web, bounds, exterior, outside]) object.delete();
  return gap;
}

function warpBlank(depth) {
  // The zero-gain plain span uses the exact source faces, with no resampling.
  if (!organic && depth === 0) return original;
  const curved = refined.warp(vertex => {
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
  // Bound simplification to one micrometre on the uncut solid only.
  const warped = curved.simplify(0.001);
  curved.delete();
  return warped;
}

try {
  for (const input of process.argv.slice(2).filter(arg => !arg.startsWith('--'))) {
    const depth = Number(input);
    if (!Number.isInteger(depth) || depth < 0 || depth > 160) throw new Error('Depth gain must use per-mille units.');
    const variant = `topology-open-span-${control ? 'control-' : ''}${organic ? 'organic-' : ''}${depth}`;
    const warped = warpBlank(depth);
    const minimumRailMm = control ? null : minimumRail(warped);
    if (!control && !(minimumRailMm >= 1)) throw new Error(`Rail below 1 mm in ${variant}.`);
    const opened = control ? warped : warped.subtract(cut);
    // Collapse only sub-micrometre slivers left by the boolean.
    const cleaned = opened.simplify(0.0001);
    // Long, flat source rails can span an entire gmsh chart. Subdivide the
    // unchanged plane without moving its cut edges or warping the openings.
    const edited = warped === original && !control ? cleaned.refineToLength(0.75) : cleaned;
    if (edited !== cleaned) cleaned.delete();
    if (opened !== original) opened.delete();
    if (!control && warped !== original) warped.delete();
    const newOpenings = edited.genus() - original.genus();
    const pieces = edited.decompose();
    const count = pieces.length;
    for (const piece of pieces) piece.delete();
    if (edited.status() !== 'NoError' || count !== 1 || newOpenings !== (control ? 0 : cutters.length)) {
      throw new Error(`Invalid edited solid: ${variant}`);
    }
    const mesh = edited.getMesh();
    const stl = encodeCheckedSTL(mesh.vertProperties, mesh.triVerts, 'Solo12 open truss span, dimensions in mm');
    const volume = edited.volume();
    const outside = edited.subtract(original);
    // Material outside the source solid: zero means the design stays in the original envelope.
    const addedVolumeMm3 = outside.volume();
    if (outside.status() !== 'NoError' || !(addedVolumeMm3 >= 0 && addedVolumeMm3 < volume)) {
      throw new Error(`Invalid outside volume for ${variant}.`);
    }
    outside.delete();
    const record = {
      volume, newOpenings, minimumRailMm, peakDepthGain: depth / 1000,
      checkedStlSha256: createHash('sha256').update(stl).digest('hex'),
      removedVolumeMm3: source.volume - volume, addedVolumeMm3,
    };
    await writeFile(new URL(`${variant}.json`, output), JSON.stringify(record, null, 2) + '\n');
    await writeFile(new URL(`solo12-gait-${variant}.stl`, output), stl);
    edited.delete();
    console.log(variant, record);
  }
} finally {
  for (const object of [original, cut, refined, ...cutters]) object.delete();
}
