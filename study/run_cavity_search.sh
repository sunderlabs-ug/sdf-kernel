#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python study/expand_cavities.py
for label in wide max low; do
    name="topology-volumetric-$label"
    node study/export_volumetric.mjs "$name"
    python study/voxel_mesh.py "$name" coarse
    python study/run_fea.py "$name" coarse
done
python study/cavity_search_report.py
