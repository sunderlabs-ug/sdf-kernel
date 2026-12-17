// Matrix-free Q1 action. Tiles of one colour have disjoint nodes, so there
// are no atomic adds and the reduction order is independent of scheduling.
#include <cstddef>
#ifdef __APPLE__
#include <dispatch/dispatch.h>
#endif

using Pair = double __attribute__((vector_size(16)));

static void applyTile(int N, int begin, int end, const int *nodes, const double *matrix,
                      const int *ids, const double *scale, const double *x, double *y) {
    for (int e = begin; e < end; ++e) {
        const int *v = nodes + 8 * e;
        const double *ke = matrix + 576 * ids[e];
        for (int k = 0; k < N; ++k) {
            Pair sum[12] = {};
            // Subtract a rigid translation before multiplying to retain precision
            // on long, slender parts. A constant displacement has zero strain.
            const double *base = x + 3 * N * v[0] + k;
            for (int j = 1; j < 8; ++j) {
                const double *src = x + 3 * N * v[j] + k;
                for (int d = 0; d < 3; ++d) {
                    const double a = src[N*d] - base[N*d];
                    const double *row = ke + (3*j + d) * 24;
                    for (int r = 0; r < 12; ++r) {
                        Pair coeff;
                        __builtin_memcpy(&coeff, row + 2*r, sizeof(coeff));
                        sum[r] += coeff * a;
                    }
                }
            }
            double values[24];
            __builtin_memcpy(values, sum, sizeof(values));
            for (int j = 0; j < 8; ++j)
                for (int d = 0; d < 3; ++d)
                    y[(3*v[j]+d)*N + k] += scale[e] * values[3*j+d];
        }
    }
}

extern "C" void multiply(int N, const int *tiles, const int *colors, const int *nodes, const double *matrix,
                         const int *ids, const double *scale, const double *x, double *y) {
    for (int c = 0; c < 8; ++c) {
        int first = colors[c], n = colors[c+1] - first;
        auto run = [=](int t) {
            applyTile(N, tiles[first+t], tiles[first+t+1], nodes, matrix, ids, scale, x, y);
        };
#ifdef __APPLE__
        if (n > 2) {
            dispatch_apply(n, DISPATCH_APPLY_AUTO, ^(size_t i) { run(i); });
            continue;
        }
#else
#pragma omp parallel for if(n > 2)
#endif
        for (int t = 0; t < n; ++t) run(t);
    }
}
