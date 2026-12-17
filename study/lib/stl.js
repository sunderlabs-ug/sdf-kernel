import { checkSurface } from './surface.js';

// Weld on the coordinates the binary STL reader will see. Do the arithmetic
// in double precision, with one explicit round-to-float32 at the boundary.
function quantize(positions, indices) {
  if (!indices.length || indices.length % 3 || positions.length % 3) throw new Error('Incomplete STL mesh.');
  const vertices = [], ids = new Map(), remap = new Uint32Array(positions.length / 3);
  for (let i = 0; i < positions.length; i += 3) {
    const point = [Math.fround(positions[i]), Math.fround(positions[i+1]), Math.fround(positions[i+2])];
    if (!point.every(Number.isFinite)) throw new Error('Invalid STL coordinate.');
    const key = point.join(',');
    if (!ids.has(key)) {
      ids.set(key, vertices.length / 3);
      vertices.push(...point);
    }
    remap[i/3] = ids.get(key);
  }
  const faces = Uint32Array.from(indices, id => {
    if (!Number.isInteger(id) || id < 0 || id >= remap.length) throw new Error('Invalid STL index.');
    return remap[id];
  });
  return [Float64Array.from(vertices), faces];
}

export function encodeCheckedSTL(positions, indices, title) {
  const mesh = quantize(positions, indices);
  checkSurface(...mesh);
  return serialize(...mesh, title);
}

export function encodeSTL(positions, indices, title) {
  return serialize(...quantize(positions, indices), title);
}

function serialize(positions, indices, title) {
  const count = indices.length / 3;
  const bytes = Buffer.alloc(84 + 50 * count);
  bytes.write(title, 0, 80);
  bytes.writeUInt32LE(count, 80);
  for (let triangle = 0; triangle < count; triangle++) {
    const row = 84 + triangle * 50;
    const [a, b, c] = Array.from(indices.subarray(3 * triangle, 3 * triangle + 3),
      index => positions.subarray(3 * index, 3 * index + 3));
    const u = Array.from(b, (value, axis) => value - a[axis]);
    const v = Array.from(c, (value, axis) => value - a[axis]);
    const normal = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const length = Math.hypot(...normal);
    if (!(length > 0)) throw new Error('Degenerate output triangle.');
    for (let axis = 0; axis < 3; axis++) {
      bytes.writeFloatLE(normal[axis] / length, row + 4 * axis);
      bytes.writeFloatLE(a[axis], row + 12 + 4 * axis);
      bytes.writeFloatLE(b[axis], row + 24 + 4 * axis);
      bytes.writeFloatLE(c[axis], row + 36 + 4 * axis);
    }
  }
  return bytes;
}
