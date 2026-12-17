// Split every cube along its minimum-to-maximum diagonal, as in metal/sdf.metal.
// Adjacent cubes then agree on every face, including saddle configurations.
const TETS = [[0,1,3,7], [0,1,5,7], [0,2,3,7], [0,2,6,7], [0,4,5,7], [0,4,6,7]];

export function contour(field, {shape: [nx, ny, nz], origin, voxel_mm: h}) {
  if (field.length !== nx * ny * nz || !field.every(Number.isFinite)) {
    throw new Error('Expected a finite sample at every density grid point.');
  }
  const indices = [], positions = [], ids = new Map();
  const offsets = [0, 1, nx, nx+1, nx*ny, nx*ny+1, nx*ny+nx, nx*ny+nx+1];
  const at = (id, k) => k === 0 ? id % nx : k === 1 ? Math.floor(id / nx) % ny : Math.floor(id / (nx * ny));

  // Every tetrahedron edge advances along one of seven positive grid directions.
  // Emit its crossing once, even if several cubes visit the edge in reverse.
  function edge(a, b) {
    const key = Math.min(a, b) * 8 + offsets.indexOf(Math.abs(a - b));
    if (ids.has(key)) return ids.get(key);
    const index = positions.length / 3;
    ids.set(key, index);
    // Keep distinct crossings distinct after float32 export, even when the
    // projected density equals 0.5 exactly. Limit the shift to 0.1% of the edge.
    const t = Math.min(1 - 1e-3, Math.max(1e-3, field[a] / (field[a] - field[b])));
    for (let k = 0; k < 3; k++) positions.push(origin[k] + h * (at(a, k) + t * (at(b, k) - at(a, k))));
    return index;
  }

  function face(i, j, k, inside, outside) {
    const u = [0,1,2].map(d => positions[3*j+d] - positions[3*i+d]);
    const v = [0,1,2].map(d => positions[3*k+d] - positions[3*i+d]);
    const toward = [0,1,2].map(d => at(outside, d) - at(inside, d));
    const direction = (u[1]*v[2] - u[2]*v[1]) * toward[0] + (u[2]*v[0] - u[0]*v[2]) * toward[1]
                    + (u[0]*v[1] - u[1]*v[0]) * toward[2];
    if (direction > 0) indices.push(i, j, k);
    else indices.push(i, k, j);
  }

  for (let z = 0; z < nz-1; z++) for (let y = 0; y < ny-1; y++) for (let x = 0; x < nx-1; x++) {
    const base = x + nx * (y + ny * z);
    if (offsets.every(i => (field[base+i] >= 0) === (field[base] >= 0))) continue;
    for (const tet of TETS) {
      const inside = [], outside = [];
      for (const k of tet) {
        const id = base + offsets[k];
        (field[id] >= 0 ? inside : outside).push(id);
      }
      if (!inside.length || !outside.length) continue;
      const [a, b, c] = inside, [p, q, r] = outside;
      if (inside.length === 1) face(edge(a,p), edge(a,q), edge(a,r), a, p);
      else if (outside.length === 1) face(edge(a,p), edge(b,p), edge(c,p), a, p);
      else {
        face(edge(a,p), edge(a,q), edge(b,q), a, p);
        face(edge(a,p), edge(b,q), edge(b,p), a, p);
      }
    }
  }
  return {numProp: 3, vertProperties: Float32Array.from(positions), triVerts: Uint32Array.from(indices)};
}
