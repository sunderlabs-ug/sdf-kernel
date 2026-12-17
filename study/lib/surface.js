// Check the actual float32 surface. Adjacent triangles can share an edge or
// vertex, but the interiors of two distinct faces must never overlap.
const sub = (a, b) => [a[0]-b[0], a[1]-b[1], a[2]-b[2]];
const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];

// The separating axes for two triangles are their normals and the nine
// edge cross-products. Coplanar faces also need in-plane separating axes.
function overlap(a, b, normalA, normalB) {
  function separates(axis) {
    const x = a.map(p => dot(sub(p, a[0]), axis));
    const y = b.map(p => dot(sub(p, a[0]), axis));
    return Math.max(...x) < Math.min(...y) || Math.max(...y) < Math.min(...x);
  }
  if (separates(normalA) || separates(normalB)) return false;
  const edges = face => face.map((p, i) => sub(face[(i+1) % face.length], p));
  const u = edges(a), v = edges(b);
  for (const edge of u) {
    if (separates(cross(edge, normalA))) return false;
    for (const other of v) if (separates(cross(edge, other))) return false;
  }
  return !v.some(edge => separates(cross(edge, normalB)));
}

function intersects(a, b) {
  const shared = a.points.filter(p => b.points.includes(p));
  if (shared.length === 3) return true;
  if (shared.length === 2) {
    const axis = cross(a.normal, b.normal);
    return dot(axis, axis) <= 1e-24 * dot(a.normal, a.normal) * dot(b.normal, b.normal)
        && dot(a.normal, b.normal) < 0;
  }
  if (shared.length === 1) {
    // Any intersection extending past the common point reaches an opposite edge.
    const opposite = face => face.points.filter(p => p !== shared[0]);
    return overlap(opposite(a), b.points, a.normal, b.normal)
        || overlap(opposite(b), a.points, b.normal, a.normal);
  }
  return overlap(a.points, b.points, a.normal, b.normal);
}

// Bound whole groups before comparing individual triangles. Long flat
// rails can place thousands of triangles across the same splitting plane.
function tree(faces) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const face of faces) {
    for (let k = 0; k < 3; ++k) {
      lo[k] = Math.min(lo[k], face.lo[k]);
      hi[k] = Math.max(hi[k], face.hi[k]);
    }
  }
  const size = faces.length;
  if (size <= 8) return {lo, hi, size, faces};
  const span = sub(hi, lo);
  const k = span.indexOf(Math.max(...span));
  const left = [], right = [];
  for (const face of faces) {
    (face.lo[k] + face.hi[k] < hi[k] + lo[k] ? left : right).push(face);
  }
  if (!left.length || !right.length) return {lo, hi, size, faces};
  return {lo, hi, size, left: tree(left), right: tree(right)};
}

function disjoint(a, b) {
  return a.lo[0] > b.hi[0] || a.hi[0] < b.lo[0] || a.lo[1] > b.hi[1] || a.hi[1] < b.lo[1]
      || a.lo[2] > b.hi[2] || a.hi[2] < b.lo[2];
}

function checkPairs(a, b = a) {
  if (disjoint(a, b)) return;
  if (a === b && a.left) {
    checkPairs(a.left);
    checkPairs(a.right);
    checkPairs(a.left, a.right);
  } else if (a.left && (!b.left || a.size >= b.size)) {
    checkPairs(a.left, b);
    checkPairs(a.right, b);
  } else if (b.left) {
    checkPairs(a, b.left);
    checkPairs(a, b.right);
  } else {
    for (const x of a.faces) for (const y of b.faces) {
      if ((a === b && x.id >= y.id) || disjoint(x, y)) continue;
      if (intersects(x, y)) throw new Error(`Self-intersection at STL triangles ${x.id}, ${y.id}.`);
    }
  }
}

// Walk the link of each vertex once. Matching edge counts alone allow two
// otherwise closed shells to touch at a single, non-manifold vertex.
function checkFans(edges, size) {
  const seen = new Uint8Array(size);
  for (const edge of edges.keys()) {
    const a = Math.floor(edge / size), start = edge % size;
    if (seen[a]) throw new Error(`Non-manifold STL vertex ${a}.`);
    seen[a] = 1;
    let b = start;
    do {
      const key = a * size + b;
      const c = edges.get(key);
      if (c === undefined) throw new Error(`Open STL edge ${a}, ${b}.`);
      edges.delete(key);
      b = c;
    } while (b !== start);
  }
}

export function checkSurface(positions, indices) {
  const faces = [], edges = new Map();
  let volume6 = 0;
  const vertices = Array.from({length: positions.length / 3}, (_, i) =>
    [positions[3*i], positions[3*i+1], positions[3*i+2]]);
  for (let i = 0; i < indices.length; i += 3) {
    const ids = Array.from(indices.subarray(i, i+3));
    const points = ids.map(id => vertices[id]);
    const vectors = points.map((p, k) => sub(points[(k+1)%3], p));
    const normal = cross(vectors[0], vectors[1]);
    if (!(dot(normal, normal) > 0)) throw new Error(`Degenerate STL triangle ${i/3}.`);
    volume6 += dot(sub(points[0], vertices[indices[0]]), normal);
    for (let k = 0; k < 3; ++k) {
      const a = ids[k], b = ids[(k+1)%3];
      const key = a * vertices.length + b;
      if (edges.has(key)) throw new Error(`Repeated directed STL edge ${a}, ${b}.`);
      edges.set(key, ids[(k+2)%3]);
    }
    const bounds = fn => [0,1,2].map(k => fn(points[0][k], points[1][k], points[2][k]));
    faces.push({id: i/3, points, normal, lo: bounds(Math.min), hi: bounds(Math.max)});
  }
  checkFans(edges, vertices.length);
  if (!(volume6 > 0)) throw new Error('Expected positive signed STL volume.');
  checkPairs(tree(faces));
}
