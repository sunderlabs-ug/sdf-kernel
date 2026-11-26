/-!
# Float64 reference scenes

`FShape` mirrors `SdfKernel.Shape` (Spec.lean) over `Float`. Its recursive
`eval` is the float64 reference; `prog` is the postorder program the Metal
interpreter runs. The two evaluators are independent, so the harness also
tests the encoding. The correspondence `FShape ↔ Shape` is by construction,
not proven.
-/

namespace SdfKernel

structure V3 where
  x : Float
  y : Float
  z : Float

def V3.sub (a b : V3) : V3 := ⟨a.x - b.x, a.y - b.y, a.z - b.z⟩
def V3.dot (a b : V3) : Float := a.x * b.x + a.y * b.y + a.z * b.z
def V3.add (a b : V3) : V3 := ⟨a.x + b.x, a.y + b.y, a.z + b.z⟩
def V3.maxAbs (a : V3) : Float := max a.x.abs (max a.y.abs a.z.abs)

inductive FShape where
  | sphere (c : V3) (r : Float)
  | plane (n : V3) (d : Float)
  | union (a b : FShape)
  | inter (a b : FShape)
  | diff (a b : FShape)
  | offset (a : FShape) (r : Float)

namespace FShape

def eval : FShape → V3 → Float
  | sphere c r, p => Float.sqrt ((p.sub c).dot (p.sub c)) - r
  | plane n d, p => n.dot p - d
  | union a b, p => min (a.eval p) (b.eval p)
  | inter a b, p => max (a.eval p) (b.eval p)
  | diff a b, p => max (a.eval p) (-(b.eval p))
  | offset a r, p => a.eval p - r

/-- Exact encoding: every number is emitted as its IEEE-754 bit pattern. -/
def bits (x : Float) : String := toString x.toBits

def prog : FShape → List String
  | sphere c r => [s!"S {bits c.x} {bits c.y} {bits c.z} {bits r}"]
  | plane n d => [s!"P {bits n.x} {bits n.y} {bits n.z} {bits d}"]
  | union a b => a.prog ++ b.prog ++ ["U"]
  | inter a b => a.prog ++ b.prog ++ ["I"]
  | diff a b => a.prog ++ b.prog ++ ["D"]
  | offset a r => a.prog ++ [s!"O {bits r}"]

/-- Largest parameter magnitude, used for the float32 error bound. -/
def paramMag : FShape → Float
  | sphere c r => c.maxAbs + r.abs
  | plane _ d => d.abs
  | union a b | inter a b | diff a b => max a.paramMag b.paramMag
  | offset a r => a.paramMag + r.abs

def translate (t : V3) : FShape → FShape
  | sphere c r => sphere (c.add t) r
  | plane n d => plane n (d + n.dot t)
  | union a b => union (a.translate t) (b.translate t)
  | inter a b => inter (a.translate t) (b.translate t)
  | diff a b => diff (a.translate t) (b.translate t)
  | offset a r => offset (a.translate t) r

end FShape

/-- Axis-aligned box as the intersection of six half-spaces (a 1-Lipschitz bound). -/
def box (c : V3) (h : Float) : FShape :=
  .inter (.inter (.inter (.plane ⟨1, 0, 0⟩ (c.x + h)) (.plane ⟨-1, 0, 0⟩ (h - c.x)))
                 (.inter (.plane ⟨0, 1, 0⟩ (c.y + h)) (.plane ⟨0, -1, 0⟩ (h - c.y))))
         (.inter (.plane ⟨0, 0, 1⟩ (c.z + h)) (.plane ⟨0, 0, -1⟩ (h - c.z)))

structure Scene where
  name : String
  shape : FShape
  origin : V3   -- chosen exactly representable in float32
  n : Nat := 129
  s : Float := 1 / 64  -- power of two, so grid points are exact in float32
  half : Nat := 4

def Scene.point (sc : Scene) (i j k : Nat) : V3 :=
  ⟨sc.origin.x + i.toFloat * sc.s, sc.origin.y + j.toFloat * sc.s, sc.origin.z + k.toFloat * sc.s⟩

/-- Bound on |intermediate values|: grid point norm plus largest parameter. -/
def Scene.magnitude (sc : Scene) : Float :=
  let far := sc.origin.maxAbs + sc.n.toFloat * sc.s
  Float.sqrt 3 * far + sc.shape.paramMag

/-- Two blended spheres with a box bite taken out. -/
def part : FShape :=
  .diff (.union (.sphere ⟨0, 0, 0⟩ 0.6) (.sphere ⟨0.45, 0.2, 0⟩ 0.4))
        (.offset (box ⟨0, 0, 0.45⟩ 0.25) 0.05)

def far : V3 := ⟨1024, 1024, 1024⟩

/-- A diagonal plane passing `δ = 1e-6` beyond the corners of a slab of cells,
so each such cell centre sits at true value `h - δ`: below the threshold in
float64, but indistinguishable from it in float32. -/
def adversarial : Scene :=
  let o : V3 := ⟨1023, 1023, 1023⟩
  let s : Float := 1 / 64
  let inv : Float := 1 / Float.sqrt 3
  let k : Float := 24  -- corner lattice index sum (corners sit at multiples of 8s)
  let cornerSum := 3 * 1023 + 8 * s * k
  { name := "adversarial", origin := o, s := s,
    shape := .plane ⟨inv, inv, inv⟩ (cornerSum * inv + 1e-6) }

def scenes : List Scene :=
  [ { name := "typical", shape := part, origin := ⟨-1, -1, -1⟩ },
    { name := "far", shape := part.translate far, origin := ⟨1023, 1023, 1023⟩ },
    adversarial ]

end SdfKernel
