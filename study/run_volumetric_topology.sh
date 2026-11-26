#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python study/volumetric_topology.py
node study/export_volumetric.mjs
for resolution in coarse fine; do
    python study/voxel_mesh.py topology-volumetric "$resolution"
    python study/run_fea.py topology-volumetric "$resolution"
done
PYTHONPATH=study python -c 'from advanced_report import write_report; write_report(("topology-volumetric",), "topology-volumetric-report.json")'
