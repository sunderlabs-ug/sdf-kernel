# Live curved-rib study

Run on a Mac with Metal, Swift, Lean, Node.js, and a WebGPU-enabled browser.
Install Studio's Node dependencies and the [study Python environment](../study/README.md)
at `.venv-gait` for the structural check. From the repository root:

```sh
npm --prefix studio run live
```

Open [the local study](http://127.0.0.1:5192/live.html). The startup command
builds the Lean reference, emits the 17 allowed edits, and checks each
program and its numerical threshold before starting the local server. Move
**Center opening** to edit the solid. **Download STL** uses the bytes
from the edit response. **Run structural check** evaluates those bytes
against the smallest opening using nominal PA12, a fixed left pad, and
10 N of distributed lateral load on the right pad. The report covers
1.25 and 1.0 mm linear FEA screens. The browser verifies the input hash.

The browser runs the viewport. The native Metal process classifies
tiles with a threshold that accounts for float32 error, then evaluates
the field only at grid points incident to uncertain tiles. Swift
extracts the surface with marching tetrahedra and writes the binary STL.
The preview uses the resulting STL's triangles. Clearance is the
distance along the X axis from the cutting spheres to the protected
end pads. Rib gap is the minimum gap between the edited cutter and the
two neighboring cutters.

The Lean proof applies to the sign of the field in a classified tile.
The interval checker supplies the finite-precision error premise for
the emitted programs. These checks leave the discretized mesh's geometric
accuracy and the linear FEA as separate numerical results. The specimen
is purpose-built, with a 97³ grid and one discrete parameter. The structural
check covers the stated static fixture.

## Verify and benchmark

```sh
.venv-gait/bin/python metal/verify_live.py
```

This checks all 17 sparse and dense Metal edit responses for identical
STL bytes, consistent winding, closed edges, and the three through-openings.
It writes `out/live-parity.json`.

In the live page's developer console, run `await window.benchMetal()`.
The runner warms both paths, alternates their order, and times four
replays of all edits per mode. Dense and sparse modes share the same
geometry, triangle extraction, mesh encoding, and browser renderer.
The returned observations include these wall times.

- `metalMS` includes Metal buffer allocation, submission, and completion.
- `nativeMS` extends that measurement through mesh extraction and STL encoding.
- `responseMS` ends when the browser receives the complete binary STL.
- `submittedMS` ends after browser mesh upload is requested through Three.js.
- `frameMS` ends after two animation-frame callbacks. It gives the browser a
  paint opportunity and includes refresh scheduling.
