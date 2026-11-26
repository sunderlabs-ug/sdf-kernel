#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

# Build the source and bore references with study/run.sh first.
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python study/topology.py
python study/topology.py --trim
for part in topology topology-matched topology-trimmed; do
    node study/export_topology.mjs "$part"
    for resolution in coarse fine; do
        python study/voxel_mesh.py "$part" "$resolution"
        python study/run_fea.py "$part" "$resolution"
    done
done
python study/topology_report.py
