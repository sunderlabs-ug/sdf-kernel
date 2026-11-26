import SdfKernel.Live

/-! Writes `out/<scene>.prog` (exact program + grid) and `out/<scene>.ref`
(float64 SDF on the grid, little-endian, x fastest). -/

open SdfKernel

def pushU64 (b : ByteArray) (v : UInt64) : ByteArray := Id.run do
  let mut b := b
  for i in [0:8] do
    b := b.push (v >>> (8 * i).toUInt64).toUInt8
  return b

def writeScene (sc : Scene) : IO Unit := do
  let header := s!"grid {sc.n.toFloat.toBits} {sc.origin.x.toBits} {sc.origin.y.toBits} \
    {sc.origin.z.toBits} {sc.s.toBits} {sc.half.toFloat.toBits}"
  let lines := header :: s!"magnitude {sc.magnitude.toBits}" :: sc.shape.prog
  IO.FS.writeFile s!"out/{sc.name}.prog" (String.intercalate "\n" lines ++ "\n")
  let mut buf := ByteArray.emptyWithCapacity (sc.n ^ 3 * 8)
  for k in [0:sc.n] do
    for j in [0:sc.n] do
      for i in [0:sc.n] do
        buf := pushU64 buf (sc.shape.eval (sc.point i j k)).toBits
  IO.FS.writeBinFile s!"out/{sc.name}.ref" buf
  IO.println s!"{sc.name}: {sc.n}^3 grid, {sc.shape.prog.length} ops"

def main (args : List String) : IO Unit := do
  IO.FS.createDirAll "out"
  if args == ["live"] then
    for sc in liveScenes do writeScene sc
  else if args.isEmpty then
    for sc in scenes do writeScene sc
  else throw (IO.userError "Usage: ref [live]")
