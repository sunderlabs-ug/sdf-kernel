#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
lake build
.lake/build/bin/ref live
swiftc -O metal/host.swift -o metal/host
swiftc -O metal/live/*.swift -o out/live-engine
set --
for step in 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do
    set -- "$@" "rib-$step"
done
python3 metal/verify_margin.py metal/host metal/sdf.metal out "$@" > out/live-certification.log
exec node studio/live/server.js
