import assert from 'node:assert/strict';
import test from 'node:test';
import { encodeCheckedSTL, encodeSTL } from './stl.js';

const points = [0,0,0, 2,0,0, 0,2,0, 0,0,2];
const faces = [0,2,1, 0,1,3, 0,3,2, 1,2,3];

test('STL preflight accepts a closed shell with shared edges', () => {
  const bytes = encodeCheckedSTL(points, faces, 'tet');
  assert.equal(bytes.readUInt32LE(80), 4);
  assert.equal(bytes.length, 84 + 4 * 50);
});

test('STL preflight rejects open and intersecting shells', () => {
  assert.throws(() => encodeCheckedSTL(points, faces.slice(3), 'open'), /Open STL edge/);
  const translated = points.map(x => x + 0.25);
  assert.throws(() => encodeCheckedSTL([...points, ...translated], [...faces, ...faces.map(i => i+4)], 'cross'),
    /Self-intersection/);
});

test('float32 conversion cannot silently collapse edges', () => {
  assert.throws(() => encodeSTL([1,0,0, 1 + 1e-10,0,0, 0,1,0], [0,1,2], 'bad'), /Degenerate/);
});

test('STL preflight rejects inward winding and vertex-only shell connections', () => {
  assert.throws(() => encodeCheckedSTL(points, faces.slice().reverse(), 'inside-out'), /positive signed/);
  const mirrored = points.map(x => -x);
  const connected = [...faces, ...faces.map(i => i + 4).reverse()];
  assert.throws(() => encodeCheckedSTL([...points, ...mirrored], connected, 'pinched'), /Non-manifold/);
});

test('STL preflight checks intersecting shells across spatial partitions', () => {
  const shells = [-8, -4, 0, 4, 8];
  const vertices = shells.flatMap(x => points.map((p, i) => i % 3 === 0 ? p + x : p));
  const triangles = shells.flatMap((_, i) => faces.map(id => id + 4*i));
  assert.doesNotThrow(() => encodeCheckedSTL(vertices, triangles, 'separate'));
  const crossing = points.map((p, i) => i % 3 === 0 ? p - 0.25 : p + 0.25);
  assert.throws(() => encodeCheckedSTL([...vertices, ...crossing], [...triangles, ...faces.map(i => i+20)],
    'crossing'), /Self-intersection/);
});
