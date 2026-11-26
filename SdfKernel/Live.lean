import SdfKernel.Scene

namespace SdfKernel

private def block (x y z : Float) : FShape :=
  .inter (.inter (.sphere ⟨0, 0, 0⟩ 1.31)
    (.inter (.plane ⟨1, 0, 0⟩ x) (.plane ⟨-1, 0, 0⟩ x)))
    (.inter (.inter (.plane ⟨0, 1, 0⟩ y) (.plane ⟨0, -1, 0⟩ y))
      (.inter (.plane ⟨0, 0, 1⟩ z) (.plane ⟨0, 0, -1⟩ z)))

private def opening (x y direction radius : Float) : FShape :=
  .union (.sphere ⟨x - 0.115, y - direction * 0.04, 0⟩ (radius * 0.91))
    (.union (.sphere ⟨x, y, 0⟩ radius)
      (.sphere ⟨x + 0.115, y + direction * 0.04, 0⟩ (radius * 0.86)))

def liveScenes : List Scene :=
  (List.range 17).map fun i =>
    let radius := 0.19 + i.toFloat / 320
    let windows := .union (opening (-0.66) 0.06 1 0.21)
      (.union (opening (-0.02) (-0.08) (-1) radius) (opening 0.62 0.08 1 0.21))
    { name := s!"rib-{i}", shape := .diff (block 1.247 0.43 0.129) windows,
      origin := ⟨-1.5, -1.5, -1.5⟩, n := 97, s := 1/32, half := 4 }

end SdfKernel
