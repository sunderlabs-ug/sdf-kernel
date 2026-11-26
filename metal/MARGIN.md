# Metal cell margin

Run from the repository root on macOS with Metal, Swift, Lean, and Python 3.

```sh
lake build
.lake/build/bin/ref
swiftc -O metal/host.swift -o metal/host
python3 metal/verify_margin.py metal/host metal/sdf.metal out typical far adversarial
```

The verifier checks each emitted program at every cell center. Its exact
integer intervals enclose two evaluations of the same constructive solid
geometry expression. The real evaluation treats the emitted parameters as
exact dyadic numbers and normalizes each plane direction to unit length. The
Metal evaluation encloses the parameter conversions and each shader operation
using the binary32 neighbors of its interval endpoints. This covers round to
nearest, round toward zero, and optional subnormal flushing. The shader uses
explicit products and sums, precise square root, and disabled contraction.

The interval endpoints are multiples of 2⁻¹⁶⁰. Each multiplication and division
rounds the lower endpoint down and the upper endpoint up. Square root uses
integer square root on the scaled endpoints, with the upper endpoint increased
if necessary. Addition, negation, minimum, and maximum preserve containment.
Subtracting the real interval from the Metal interval bounds the signed error.
The verifier rejects a program if any center exceeds its error budget.

The Swift host reports the binary32 threshold it sends to Metal. The verifier
checks that the threshold minus the budget is nonnegative and that its square
is at least three times the squared cell half-width. The Lean theorems
`cell_outside_threshold` and `cell_inside_threshold` combine those inequalities
with the center error bound to fix the sign throughout the continuous cell.

The numerical proof trusts the Python interval checker and the correspondence
between its evaluator and the Metal source under Apple's floating-point
specification. Lean checks the geometric implication. The Swift harness also
checks the GPU's classifications against its separate sampled float64 reference.
