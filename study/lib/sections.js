function lowerBound(planes, x) {
  let low = 0;
  let high = planes.length;
  while (low < high) {
    const mid = (low + high) >>> 1;
    if (planes[mid] < x) low = mid + 1;
    else high = mid;
  }
  return low;
}

// Slice outward-wound triangles. Ascending and descending X crossings give
// opposite ends of an oriented edge in the YZ plane. Green's theorem sums
// the moments from the edges directly, including the negative loops of holes.
export function sectionMoments({ positions, indices }, planes) {
  const sums = new Float64Array(6 * planes.length);
  for (let face = 0; face < indices.length; face += 3) {
    const a = 3 * indices[face];
    const b = 3 * indices[face + 1];
    const c = 3 * indices[face + 2];
    const min = Math.min(positions[a], positions[b], positions[c]);
    const max = Math.max(positions[a], positions[b], positions[c]);
    if (min === max) continue;
    for (let i = lowerBound(planes, min); i < planes.length && planes[i] < max; i++) {
      const x = planes[i];
      let y0, z0, y1, z1;
      let u = a;
      let v = b;
      for (let edge = 0; edge < 3; edge++) {
        const xu = positions[u];
        const xv = positions[v];
        if ((xu <= x && x < xv) || (xv <= x && x < xu)) {
          const t = (x - xu) / (xv - xu);
          const y = positions[u + 1] + t * (positions[v + 1] - positions[u + 1]);
          const z = positions[u + 2] + t * (positions[v + 2] - positions[u + 2]);
          if (xu < xv) {
            y0 = y;
            z0 = z;
          } else {
            y1 = y;
            z1 = z;
          }
        }
        u = v;
        v = edge === 0 ? c : a;
      }
      const cross = y1 * z0 - y0 * z1;
      const j = 6 * i;
      sums[j] += cross;
      sums[j + 1] += (y0 + y1) * cross;
      sums[j + 2] += (z0 + z1) * cross;
      sums[j + 3] += (z0 ** 2 + z0 * z1 + z1 ** 2) * cross;
      sums[j + 4] += (y0 ** 2 + y0 * y1 + y1 ** 2) * cross;
      sums[j + 5] += (2 * y0 * z0 + y0 * z1 + y1 * z0 + 2 * y1 * z1) * cross;
    }
  }

  return Array.from(planes, (x, i) => {
    const j = 6 * i;
    const area = sums[j] / 2;
    const firstY = sums[j + 1] / 6;
    const firstZ = sums[j + 2] / 6;
    const iyy = sums[j + 3] / 12 - firstZ ** 2 / area;
    const izz = sums[j + 4] / 12 - firstY ** 2 / area;
    const iyz = sums[j + 5] / 24 - firstY * firstZ / area;
    if (!(area > 0 && izz > 0 && iyy * izz > iyz ** 2)) {
      throw new Error(`Missing or invalid beam section at X = ${x.toFixed(2)} mm.`);
    }
    return { x, area, iyy, izz, iyz };
  });
}
