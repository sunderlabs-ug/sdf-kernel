export function encodeSTL(positions, indices, title) {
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
