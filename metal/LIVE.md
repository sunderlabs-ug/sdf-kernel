# Curved-rib edit loop on Metal

A purpose-built specimen: a plate with three curved openings, where one
discrete parameter (the centre opening's radius) takes 17 values. Each value
is a separate program emitted by the Lean reference and certified before the
Metal engine runs it.

Run on a Mac with Metal, Swift, Lean and the
[study Python environment](../study/README.md#reproduce) at `.venv-gait`:

```sh
sh metal/run_live.sh
```

The script builds the Lean reference, emits the 17 programs, certifies each
one with [the margin verifier](MARGIN.md), compiles the Swift engine and runs
`metal/verify_live.py`. The verifier checks that sparse and dense evaluation
produce byte-identical STLs for every edit, and that each surface is closed,
consistently wound and has exactly three through-openings. It writes the
meshes to `out/live/` and timings to `out/live-benchmark.json`.

## How an edit runs

The Metal engine classifies 12³ tiles from their centre values with a
threshold that accounts for float32 error. It then evaluates the field only
at grid points incident to tiles it could not classify. Metal compacts the
uncertain tiles, counts triangles, scans rows in grid order and scatters
marching tetrahedra into a persistent buffer in the same command buffer.
For 144 uncertain tiles the two passes each visit 73,728 cells. Swift reads
the triangle count and writes the binary STL. Dense mode visits all 884,736
cells. Both paths check the same recorded STL hashes and volumes.

Timings per edit, from the engine's own clock:

- `metalMS`: upload, command submission and completion, including GPU meshing.
- `meshMS`: CPU handoff of the triangle buffer and count after completion.
- `encodeMS`: binary STL encoding.
- `nativeMS`: all of the above.

The [recorded CPU mesher run](results/live-benchmark.json) charged extraction
to `meshMS`. Compare `nativeMS` across versions. The engine allocates its
buffers once at startup and fails an edit if its output exceeds capacity.

## Structural check

```sh
.venv-gait/bin/python study/solve_live.py out/live/rib-0.stl out/live/rib-12.stl
```

This compares the smallest opening with step 12 using nominal PA12, a fixed
left pad and 10 N of distributed load on the right pad, on 1.25 mm and 1.0 mm
voxel grids. It is a linear screen for this fixture only.

## What is and is not certified

The Lean proof fixes the sign of the field on every classified tile, given
the float32 error bound that the interval checker establishes for each
emitted program. The 17 programs are certified; an arbitrary new edit needs
its own run of the checker. The certificate does not cover the mesher's
geometric accuracy, the correspondence between the Lean `FShape` and the
emitted program beyond the checked evaluation, or the structural result.
