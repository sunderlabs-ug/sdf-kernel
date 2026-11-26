import Module from 'manifold-3d';
import wasmURL from 'manifold-3d/manifold.wasm?url';
import { checkedVolume, editBore, readSourceSTL } from './solid.js';
import { assessDesign } from './structure.js';
import { DESIGN_COUNT, evaluateSweep, tradeoffFront } from './tradeoff.js';

let engine;
let original;

self.onmessage = async ({ data }) => {
  try {
    if (data.type === 'load') {
      const response = await fetch(data.url);
      if (!response.ok) throw new Error(`Part download failed (HTTP ${response.status}).`);
      const buffer = await response.arrayBuffer();
      engine = await Module({ locateFile: () => wasmURL });
      engine.setup();
      original = new engine.Manifold(new engine.Mesh(readSourceSTL(buffer)));
      self.postMessage({ type: 'ready', sourceVolume: checkedVolume(original) });
      return;
    }

    if (data.type === 'sweep') {
      const sweep = evaluateSweep(engine.Manifold, original, (count) => {
        if (count % 5 === 0 || count === DESIGN_COUNT) {
          self.postMessage({ type: 'progress', count, total: DESIGN_COUNT });
        }
      });
      self.postMessage({ type: 'sweep', ...sweep, front: tradeoffFront(sweep.designs) });
      return;
    }

    const update = editBore(engine.Manifold, original, data.diameter, data.station);
    const response = assessDesign(update);
    self.postMessage({ type: 'update', ...update, ...response }, [update.positions.buffer, update.indices.buffer]);
  } catch (error) {
    self.postMessage({ type: 'error', message: error.message });
  }
};
