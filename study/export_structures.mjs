import { mkdir, writeFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { encodeCheckedSTL } from './lib/stl.js';

const output = new URL('../out/structures/', import.meta.url);
await mkdir(output, { recursive: true });
const engine = await Module();
engine.setup();

const specimens = {
  bracket: {
    outline: [[0,-18],[9,-18],[70,-11],[80,-11],[80,11],[70,11],[9,18],[0,18]],
    windows: [[25,-3,11,8,.22],[51,5.3,14,5,-.16],[61,-6.2,10,2.7,.13]],
    depthProfile: x => ramp((x-9)/10) * ramp((71-x)/37),
  },
  bridge: {
    outline: [[0,-12],[112,-12],[112,12],[0,12]],
    windows: [[22,-1,10,7,.17],[42,1,9,7,-.22],[70,-1,9,7,-.22],[90,1,10,7,.17]],
    depthProfile: x => ramp((x-8)/14) * ramp((104-x)/14) * ramp((Math.abs(x-56)-6)/11),
    reinforcedProfile: (x, z) => {
      const span = ramp((x-8)/12) * ramp((104-x)/12);
      return z < 0 ? span : span * ramp((Math.abs(x-56)-5)/4);
    },
  },
};

function ramp(t) {
  const u = Math.max(0, Math.min(1, t));
  return u*u*(3-2*u);
}

function aperture([cx,cy,rx,ry,skew]) {
  return Array.from({length:64}, (_, index) => {
    const angle = 2 * Math.PI * index / 64;
    const u = Math.cos(angle);
    return [cx + rx*u, cy + rx*skew*u + ry * (1 + .22*u) * Math.sin(angle)];
  });
}

function exportShape(spec, gain, profile) {
  const section = new engine.CrossSection([spec.outline]);
  const blank = section.extrude(8,0,0,[1,1],true);
  section.delete();
  if (gain === null) return blank;
  const refined = blank.refineToLength(0.4);
  blank.delete();
  const warped = refined.warp(vertex => {
    vertex[2] *= 1 + gain * profile(vertex[0], vertex[2]);
  });
  refined.delete();
  const windows = new engine.CrossSection(spec.windows.map(aperture));
  const cutter = windows.extrude(16, 0, 0, [1, 1], true);
  const part = warped.subtract(cutter);
  for (const object of [windows, cutter, warped]) object.delete();
  return part;
}

const [kind, ...gains] = process.argv.slice(2);
const spec = specimens[kind];
if (!Object.hasOwn(specimens, kind) || !gains.length) throw new Error('Usage: export_structures.mjs bracket|bridge source|depth-percent ...');
for (const label of gains) {
  if (!/^(?:source|r?\d{1,2})$/.test(label)) throw new Error('Invalid depth label.');
  const reinforced = label.startsWith('r');
  if (reinforced && !spec.reinforcedProfile) throw new Error('Only the bridge has a reinforced profile.');
  const gain = label === 'source' ? null : Number(reinforced ? label.slice(1) : label)/100;
  if (gain !== null && (!Number.isFinite(gain) || gain < 0 || gain > .60)) throw new Error('Invalid depth percentage.');
  const object = exportShape(spec, gain, reinforced ? spec.reinforcedProfile : spec.depthProfile);
  try {
    const windows = gain === null ? 0 : spec.windows.length;
    if (object.status() !== 'NoError' || object.genus() !== windows) throw new Error(`Unexpected topology: ${kind} ${label}`);
    const mesh = object.getMesh();
    const bytes = encodeCheckedSTL(mesh.vertProperties,mesh.triVerts,`${kind} ${label}, dimensions in mm`);
    await writeFile(new URL(`${kind}-${label}.stl`, output), bytes);
    console.log(kind,label,`${object.volume().toFixed(2)} mm³`,`${windows} windows`);
  } finally {
    object.delete();
  }
}
