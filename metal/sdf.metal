// Float32 SDF interpreter and Lipschitz cell classifier.
// The program is a postorder encoding of the Lean `Shape` AST
// (see SdfKernel/Scene.lean). Keep the operations in sync with verify_margin.py.
#include <metal_stdlib>
using namespace metal;

#pragma METAL fp contract(off)

enum : int { OP_SPHERE = 0, OP_PLANE = 1, OP_UNION = 2, OP_INTER = 3, OP_DIFF = 4, OP_OFFSET = 5 };

struct Op { int code; float a, b, c, d; };

struct Grid {
    uint n;        // vertices per axis
    float ox, oy, oz; // exactly representable in float32 by construction
    float s;          // spacing (power of two)
    uint nops;
};

constant constexpr int STACK = 16;

static float dot3(float3 a, float3 b) {
    float3 products = a * b;
    return (products.x + products.y) + products.z;
}

static float eval_sdf(float3 p, const device Op* ops, uint nops) {
    float st[STACK];
    int sp = 0;
    for (uint i = 0; i < nops; ++i) {
        Op o = ops[i];
        switch (o.code) {
            case OP_SPHERE: {
                float3 delta = p - float3(o.a, o.b, o.c);
                st[sp++] = precise::sqrt(dot3(delta, delta)) - o.d;
                break;
            }
            case OP_PLANE:  st[sp++] = dot3(float3(o.a, o.b, o.c), p) - o.d; break;
            case OP_UNION:  sp--; st[sp - 1] = min(st[sp - 1], st[sp]); break;
            case OP_INTER:  sp--; st[sp - 1] = max(st[sp - 1], st[sp]); break;
            case OP_DIFF:   sp--; st[sp - 1] = max(st[sp - 1], -st[sp]); break;
            case OP_OFFSET: st[sp - 1] = st[sp - 1] - o.a; break;
        }
    }
    return st[0];
}

kernel void eval_grid(const device Op* ops [[buffer(0)]],
                      constant Grid& g     [[buffer(1)]],
                      device float* out    [[buffer(2)]],
                      uint3 id [[thread_position_in_grid]]) {
    if (any(id >= g.n)) return;
    float3 p = float3(g.ox, g.oy, g.oz) + float3(id) * g.s;
    out[(id.z * g.n + id.y) * g.n + id.x] = eval_sdf(p, ops, g.nops);
}

// Cells are cubes of half-width `hw` spacings centred on grid vertices.
// Ball radius h = hw * s * sqrt(3) contains the cube.
// Theorem `classify_*_approx` (SdfKernel/Spec.lean): with |f~ - f| <= eps,
// f~(c) > h + eps  => f > 0 on the ball;  f~(c) < -(h + eps) => f < 0.
struct CellParams { uint hw; uint cellsPerAxis; float threshold; };

kernel void classify_cells(const device float* sdf  [[buffer(0)]],
                           constant Grid& g          [[buffer(1)]],
                           constant CellParams& cp   [[buffer(2)]],
                           device char* out          [[buffer(3)]],
                           uint3 id [[thread_position_in_grid]]) {
    if (any(id >= cp.cellsPerAxis)) return;
    uint3 c = id * (2 * cp.hw) + cp.hw;
    float v = sdf[(c.z * g.n + c.y) * g.n + c.x];
    float t = cp.threshold;
    char r = 0;
    if (v > t) r = 1;
    else if (v < -t) r = -1;
    out[(id.z * cp.cellsPerAxis + id.y) * cp.cellsPerAxis + id.x] = r;
}

// Classify a tile directly from its center so the live loop can skip evaluation
// of grid vertices belonging solely to certified inside or outside tiles.
kernel void classify_program(const device Op* ops [[buffer(0)]],
                             constant Grid& g [[buffer(1)]],
                             constant CellParams& cp [[buffer(2)]],
                             device char* out [[buffer(3)]],
                             uint3 id [[thread_position_in_grid]]) {
    uint3 center = id * (2 * cp.hw) + cp.hw;
    float3 p = float3(g.ox, g.oy, g.oz) + float3(center) * g.s;
    float v = eval_sdf(p, ops, g.nops);
    out[(id.z * cp.cellsPerAxis + id.y) * cp.cellsPerAxis + id.x] =
        v > cp.threshold ? 1 : (v < -cp.threshold ? -1 : 0);
}

kernel void eval_active_grid(const device Op* ops [[buffer(0)]],
                             constant Grid& g [[buffer(1)]],
                             constant CellParams& cp [[buffer(2)]],
                             const device char* tiles [[buffer(3)]],
                             device float* out [[buffer(4)]],
                             uint3 id [[thread_position_in_grid]]) {
    uint size = 2 * cp.hw;
    uint n = cp.cellsPerAxis;
    uint3 lo = min((max(id, 1u) - 1u) / size, n - 1);
    uint3 hi = min(id / size, n - 1);
    for (uint z = lo.z; z <= hi.z; ++z)
        for (uint y = lo.y; y <= hi.y; ++y)
            for (uint x = lo.x; x <= hi.x; ++x)
                if (tiles[(z * n + y) * n + x] == 0) {
                    float3 p = float3(g.ox, g.oy, g.oz) + float3(id) * g.s;
                    out[(id.z * g.n + id.y) * g.n + id.x] = eval_sdf(p, ops, g.nops);
                    return;
                }
}

// Both small scans use one 256-thread group. Each lane owns a contiguous
// range, so one barrier pair suffices to propagate SIMD-group totals.
static uint prefix(uint n, uint id, uint width, threadgroup uint* sums, device uint* total) {
    uint before = simd_prefix_exclusive_sum(n);
    uint sum = simd_sum(n);
    if (id % width == 0) sums[id / width] = sum;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (id == 0) {
        uint offset = 0;
        for (uint i = 0; i < 256 / width; ++i) {
            uint count = sums[i];
            sums[i] = offset;
            offset += count;
        }
        *total = offset;
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    return sums[id / width] + before;
}

// Compact to an indirect dispatch of two 256-thread groups per 8³ tile.
// The flags remain available for skipping certified spans during the scan.
kernel void compact_tiles(const device char* flags [[buffer(0)]],
                          constant uint& total [[buffer(1)]],
                          device uint* tiles [[buffer(2)]],
                          device uint* args [[buffer(3)]], uint id [[thread_position_in_grid]],
                          uint width [[threads_per_simdgroup]]) {
    threadgroup uint sums[32];
    uint lo = total * id / 256, hi = total * (id+1) / 256, count = 0;
    for (uint i = lo; i < hi; ++i) count += flags[i] == 0;
    uint slot = prefix(count * 2, id, width, sums, args) / 2;
    for (uint i = lo; i < hi; ++i)
        if (flags[i] == 0) tiles[slot++] = i;
    if (id == 0) args[1] = args[2] = 1;
}

constant uchar4 tetrahedra[6] = {
    {0,1,3,7}, {0,1,5,7}, {0,2,3,7}, {0,2,6,7}, {0,4,5,7}, {0,4,6,7}
};
// Single sign: first vertex is isolated. Two of each sign: inside vertices
// occupy slots x,w. Order follows ascending corner ids within each sign.
constant uchar4 cases[16] = {
    {0,0,0,0}, {0,1,2,3}, {1,0,2,3}, {0,2,3,1},
    {2,0,1,3}, {0,1,3,2}, {1,0,3,2}, {3,0,1,2},
    {3,0,1,2}, {0,1,2,3}, {1,0,2,3}, {2,0,1,3},
    {2,0,1,3}, {1,0,2,3}, {0,1,2,3}, {0,0,0,0}
};

static uint3 corner(uint k) { return uint3(k & 1, (k >> 1) & 1, k >> 2); }
static uint linear(uint3 pos, uint n) { return (pos.z * n + pos.y) * n + pos.x; }
static uint3 location(uint id, uint n) { return uint3(id % n, (id / n) % n, id / (n*n)); }

static float3 edgePoint(uint a, uint b, float3 xyz, thread const float* v, constant Grid& g) {
    uint lo = min(a, b), hi = max(a, b);
    float3 start = float3(corner(lo)), end = float3(corner(hi));
    float3 p = xyz + start + (v[lo] / (v[lo] - v[hi])) * (end - start);
    return 50.0f * (float3(g.ox, g.oy, g.oz) + g.s * p);
}

struct Triangle { float3 a, b, c; };

static uint face(float3 a, float3 b, float3 c, float3 toward, device Triangle* out, uint index) {
    float direction = dot3(cross(b-a, c-a), toward);
    if (direction == 0) return 0;
    if (out) {
        out[index].a = a;
        out[index].b = direction > 0 ? b : c;
        out[index].c = direction > 0 ? c : b;
    }
    return 1;
}

// Counting uses the same float32 degeneracy test as scattering. Ordering is
// global (z,y,x), then tetrahedron and face, independent of tile compaction.
static uint polygonize(uint3 pos, constant Grid& g, const device float* grid,
                       device Triangle* out, uint base) {
    float v[8];
    uint mask = 0;
    for (uint k = 0; k < 8; ++k) {
        v[k] = grid[linear(pos + corner(k), g.n)];
        mask |= uint(v[k] < 0) << k;
    }
    if (mask == 0 || mask == 255) return 0;
    uint count = 0;
    for (uint t = 0; t < 6; ++t) {
        uchar4 tet = tetrahedra[t];
        uint code = (mask & 1) | (((mask >> tet.y) & 1) << 1)
                    | (((mask >> tet.z) & 1) << 2) | ((mask >> 4) & 8);
        if (!code || code == 15) continue;
        uchar4 order = cases[code];
        uint i = tet[order.x], j = tet[order.y], k = tet[order.z], l = tet[order.w];
        float3 toward = float3(corner(j)) - float3(corner(i));
        if (v[i] >= 0) toward = -toward;
        float3 xyz = float3(pos);
        float3 a = edgePoint(i, j, xyz, v, g), b = edgePoint(i, k, xyz, v, g);
        if (popcount(code) == 2) {
            float3 c = edgePoint(l, k, xyz, v, g), d = edgePoint(l, j, xyz, v, g);
            count += face(a, b, c, toward, out, base + count);
            count += face(a, c, d, toward, out, base + count);
        } else {
            count += face(a, b, edgePoint(i, l, xyz, v, g), toward, out, base + count);
        }
    }
    return count;
}

static uint3 active_cell(uint id, const device uint* tiles, uint width) {
    return 8 * location(tiles[id / 512], width / 8) + location(id % 512, 8);
}

kernel void count_cells(const device uint* tiles [[buffer(0)]], constant Grid& g [[buffer(1)]],
                        const device float* grid [[buffer(2)]], device uint* offsets [[buffer(3)]],
                        uint id [[thread_position_in_grid]]) {
    uint3 pos = active_cell(id, tiles, g.n-1);
    offsets[linear(pos, g.n-1)] = polygonize(pos, g, grid, nullptr, 0);
}

kernel void scan_rows(const device char* flags [[buffer(0)]], constant Grid& g [[buffer(1)]],
                      device uint* offsets [[buffer(2)]], device uint* rows [[buffer(3)]],
                      uint row [[thread_position_in_grid]]) {
    uint width = g.n - 1, tc = width / 8, count = 0;
    uint tile = ((row / width / 8) * tc + (row % width) / 8) * tc;
    for (uint x = 0; x < tc; ++x) {
        if (flags[tile + x]) continue;
        for (uint i = row * width + x*8; i < row * width + x*8 + 8; ++i) {
            uint n = offsets[i];
            offsets[i] = count;
            count += n;
        }
    }
    rows[row] = count;
}

kernel void scan_total(device uint* rows [[buffer(0)]], constant uint& size [[buffer(1)]],
                       device uint* total [[buffer(2)]], uint id [[thread_position_in_grid]],
                       uint width [[threads_per_simdgroup]]) {
    threadgroup uint sums[32];
    uint lo = size * id / 256, hi = size * (id+1) / 256, sum = 0;
    for (uint i = lo; i < hi; ++i) sum += rows[i];
    uint offset = prefix(sum, id, width, sums, total);
    for (uint i = lo; i < hi; ++i) {
        uint n = rows[i];
        rows[i] = offset;
        offset += n;
    }
}

kernel void scatter_cells(const device uint* tiles [[buffer(0)]], constant Grid& g [[buffer(1)]],
                          const device float* grid [[buffer(2)]], const device uint* offsets [[buffer(3)]],
                          const device uint* rows [[buffer(4)]], device Triangle* output [[buffer(5)]],
                          const device uint* total [[buffer(6)]], constant uint& capacity [[buffer(7)]],
                          uint id [[thread_position_in_grid]]) {
    if (*total > capacity) return;
    uint3 pos = active_cell(id, tiles, g.n-1);
    uint i = linear(pos, g.n-1);
    polygonize(pos, g, grid, output, rows[i / (g.n-1)] + offsets[i]);
}
