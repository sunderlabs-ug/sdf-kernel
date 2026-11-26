import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import Module from 'manifold-3d';
import { BORE_SEGMENTS, editBore, readSourceSTL } from '../src/solid.js';

function signedVolume({ positions, indices }) {
  let sum = 0;
  for (let i = 0; i < indices.length; i += 3) {
    const a = 3 * indices[i];
    const b = 3 * indices[i + 1];
    const c = 3 * indices[i + 2];
    sum += positions[a] * (positions[b + 1] * positions[c + 2] - positions[b + 2] * positions[c + 1])
      + positions[a + 1] * (positions[b + 2] * positions[c] - positions[b] * positions[c + 2])
      + positions[a + 2] * (positions[b] * positions[c + 1] - positions[b + 1] * positions[c]);
  }
  return sum / 6;
}

test('the pinned Solo lower leg is closed and the bore removes the expected volume', async () => {
  const bytes = await readFile(new URL('../public/parts/lower-leg-v3.stl', import.meta.url));
  const source = readSourceSTL(new Uint8Array(bytes).buffer);
  const engine = await Module();
  engine.setup();
  const original = new engine.Manifold(new engine.Mesh(source));
  try {
    assert.equal(original.status(), 'NoError');
    const sourceVolume = signedVolume({ positions: source.vertProperties, indices: source.triVerts });
    assert.ok(Math.abs(original.volume() - sourceVolume) < 0.001);
    for (let diameter = 0; diameter <= 10; diameter += 0.5) {
      const edited = editBore(engine.Manifold, original, diameter);
      const radius = diameter / 2;
      const polygonArea = BORE_SEGMENTS * radius ** 2 * Math.sin(2 * Math.PI / BORE_SEGMENTS) / 2;
      const removed = sourceVolume - edited.volume;
      assert.ok(Math.abs(removed - 3 * polygonArea) < 0.002, `${diameter} mm cut removed ${removed}`);
      assert.ok(Math.abs(signedVolume(edited) - edited.volume) < 0.002);
      assert.equal(edited.groups.some(group => group.material === 1), diameter > 0);
    }
    assert.throws(() => editBore(engine.Manifold, original, 10.5), /outside the study range/);
  } finally {
    original.delete();
  }
});
