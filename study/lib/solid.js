// The source STL is in millimetres, with X along the leg and Z through the web.
export const BORE_STATIONS = Object.freeze([28, 36, 44]);
export const DEFAULT_STATION = 36;
export const MAX_DIAMETER = 10;
export const BORE_SEGMENTS = 96;

export function readSourceSTL(buffer) {
  const data = new DataView(buffer);
  if (data.byteLength < 84) throw new Error('Incomplete part file.');
  const count = data.getUint32(80, true);
  if (data.byteLength !== 84 + count * 50 || count === 0) {
    throw new Error('Expected a binary STL with complete triangles.');
  }

  // STL repeats vertices per face. Weld identical coordinates before CSG.
  const positions = [];
  const indices = new Uint32Array(3 * count);
  const vertices = new Map();
  for (let face = 0; face < count; face++) {
    for (let corner = 0; corner < 3; corner++) {
      const offset = 96 + face * 50 + corner * 12;
      const x = data.getFloat32(offset, true);
      const y = data.getFloat32(offset + 4, true);
      const z = data.getFloat32(offset + 8, true);
      const key = `${x},${y},${z}`;
      if (!vertices.has(key)) {
        vertices.set(key, positions.length / 3);
        positions.push(x, y, z);
      }
      indices[3 * face + corner] = vertices.get(key);
    }
  }
  return { numProp: 3, vertProperties: new Float32Array(positions), triVerts: indices };
}

export function checkedVolume(solid) {
  const status = solid.status();
  if (status !== 'NoError' || solid.isEmpty()) {
    throw new Error(`The geometry engine returned an invalid solid (${status}).`);
  }
  return solid.volume();
}

export function editBore(Manifold, original, diameter, station = DEFAULT_STATION) {
  if (!Number.isFinite(diameter) || diameter < 0 || diameter > MAX_DIAMETER) {
    throw new Error('Bore diameter is outside the study range.');
  }
  if (!BORE_STATIONS.includes(station)) throw new Error('Unknown bore station.');
  const start = performance.now();
  const radius = diameter / 2;
  const cylinder = radius > 0 ? Manifold.cylinder(48, radius, radius, BORE_SEGMENTS, true) : null;
  let cutter;
  let result;
  try {
    if (cylinder) {
      cutter = cylinder.translate([station, 0, 0]);
      result = original.subtract(cutter);
    }
    const solid = result ?? original;
    const volume = checkedVolume(solid);
    const mesh = solid.getMesh();
    const groups = Array.from(mesh.runOriginalID, (_, run) => ({
      start: mesh.runIndex[run],
      count: mesh.runIndex[run + 1] - mesh.runIndex[run],
      material: mesh.backside(run) ? 1 : 0,
    }));
    return {
      diameter,
      station,
      volume,
      positions: mesh.vertProperties,
      indices: mesh.triVerts,
      groups,
      computeMs: performance.now() - start,
    };
  } finally {
    result?.delete();
    cutter?.delete();
    cylinder?.delete();
  }
}
