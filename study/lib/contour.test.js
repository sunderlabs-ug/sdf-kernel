import assert from 'node:assert/strict';
import test from 'node:test';
import { contour } from '../../topopt/contour.mjs';
import { encodeCheckedSTL } from './stl.js';

const grid = {shape: [4,4,4], voxel_mm: 1.5, origin: [-2.25,-2.25,-2.25]};

test('every non-empty cube sign mask yields closed, consistently wound float32 triangles', () => {
  // Surround the cube with empty samples so every crossing must close.
  for (let mask = 1; mask < 256; mask++) {
    const samples = new Float32Array(64).fill(-0.5);
    for (let i = 0; i < 8; i++) {
      const index = 21 + (i & 1) + 4*((i >> 1) & 1) + 16*(i >> 2);
      if (mask & (1 << i)) samples[index] = 0.5;
    }
    const {vertProperties, triVerts} = contour(samples, grid);
    const bytes = encodeCheckedSTL(vertProperties, triVerts, String(mask));
    assert.equal(bytes.readUInt32LE(80), triVerts.length / 3);
  }
});

test('zero-density ties stay on the solid side and invalid samples fail', () => {
  const samples = new Float32Array(64).fill(-0.5);
  samples[21] = 0;
  const {vertProperties, triVerts} = contour(samples, grid);
  assert.ok(encodeCheckedSTL(vertProperties, triVerts, 'tie').length > 84);
  samples[21] = NaN;
  assert.throws(() => contour(samples, grid), /finite sample/);
});
