#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

# Run with the study virtual environment on PATH.
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
node study/export_geometry.mjs
python study/check_solver.py
python study/gait.py
python study/check_gait_edit.py
for resolution in coarse fine 0p375; do
    for part in source candidate; do
        python study/voxel_mesh.py "$part" "$resolution"
        python study/run_fea.py "$part" "$resolution"
    done
done
python study/summarize.py
