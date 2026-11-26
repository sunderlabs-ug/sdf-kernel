#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
if [ "$#" -eq 0 ]; then set -- topology-gait topology-torsion topology-organic; fi
python study/advanced_topology.py "$@"
for name in "$@"; do
    node study/export_topology.mjs "$name"
    for mesh in coarse fine; do
        python study/voxel_mesh.py "$name" "$mesh"
        python study/run_fea.py "$name" "$mesh"
    done
done
python study/advanced_report.py
