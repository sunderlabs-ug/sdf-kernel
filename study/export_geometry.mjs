import { mkdir, readFile, writeFile } from 'node:fs/promises';
import Module from '../studio/node_modules/manifold-3d/manifold.js';
import { editBore, readSourceSTL } from '../studio/src/solid.js';

const output = new URL('../out/gait-fea/', import.meta.url);
await mkdir(output, { recursive: true });
const bytes = await readFile(new URL('../studio/public/parts/lower-leg-v3.stl', import.meta.url));
const engine = await Module();
engine.setup();
const original = new engine.Manifold(new engine.Mesh(readSourceSTL(new Uint8Array(bytes).buffer)));
try {
  for (const [name, diameter, station] of [['source', 0, 36], ['candidate', 8.5, 44]]) {
    const mesh = editBore(engine.Manifold, original, diameter, station);
    const result = {
      diameter, station, volume: mesh.volume,
      vertices: Array.from(mesh.positions), faces: Array.from(mesh.indices),
    };
    await writeFile(new URL(`${name}.json`, output), JSON.stringify(result));

  }
} finally {
  original.delete();
}
