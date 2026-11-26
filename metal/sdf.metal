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
