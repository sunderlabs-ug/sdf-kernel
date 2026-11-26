import Foundation
import simd

struct Surface {
    var vertices: [SIMD3<Float>] = []
    var faces: [SIMD3<Int32>] = []

    func encodeSTL() -> (Data, Double) {
        var bytes = Data(count: 84 + 50 * faces.count)
        var volume = 0.0
        bytes.withUnsafeMutableBytes { (buffer: UnsafeMutableRawBufferPointer) in
            buffer.storeBytes(of: UInt32(faces.count).littleEndian, toByteOffset: 80, as: UInt32.self)
            for (index, face) in faces.enumerated() {
                let a = vertices[Int(face.x)], b = vertices[Int(face.y)], c = vertices[Int(face.z)]
                let cross = simd_cross(b - a, c - a)
                let normal = cross / simd_length(cross)
                let row = 84 + 50 * index
                for (slot, point) in [normal, a, b, c].enumerated() {
                    let offset = row + 12 * slot
                    buffer.storeBytes(of: point.x.bitPattern.littleEndian, toByteOffset: offset, as: UInt32.self)
                    buffer.storeBytes(of: point.y.bitPattern.littleEndian, toByteOffset: offset + 4, as: UInt32.self)
                    buffer.storeBytes(of: point.z.bitPattern.littleEndian, toByteOffset: offset + 8, as: UInt32.self)
                }
                volume += Double(simd_dot(a, simd_cross(b, c))) / 6
            }
        }
        return (bytes, volume)
    }
}

private let corners = (0..<8).map { SIMD3<Int>($0 & 1, ($0 >> 1) & 1, $0 >> 2) }
// The six tetrahedra around the shared 0–7 diagonal induce matching triangles
// on the faces of neighbouring cubes.
private let tetrahedra = [[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7],
                          [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]]

func extractSurface(grid: Grid, samples: UnsafePointer<Float>, half: Int,
                    tiles: UnsafePointer<Int8>?) -> Surface {
    let n = Int(grid.n), width = n - 1, size = 2 * half, tc = width / size
    let offsets = corners.map { ($0.z * n + $0.y) * n + $0.x }
    let origin = SIMD3<Float>(grid.ox, grid.oy, grid.oz)
    var surface = Surface()
    var vertices = [UInt64: Int32]()
    for z in 0..<width {
        for y in 0..<width {
            let base = (z * n + y) * n
            let tile = ((z / size) * tc + y / size) * tc
            for x in 0..<width {
                if let tiles, tiles[tile + x / size] != 0 { continue }
                let cell = samples + base + x
                let sign = cell[0] < 0
                if offsets.dropFirst().allSatisfy({ (cell[$0] < 0) == sign }) { continue }
                let xyz = SIMD3<Float>(Float(x), Float(y), Float(z))
                func vertex(_ a: Int, _ b: Int) -> Int32 {
                    let lo = min(a, b), hi = max(a, b)
                    let low = base + x + offsets[lo], high = base + x + offsets[hi]
                    let key = UInt64(low) << 32 | UInt64(high)
                    if let id = vertices[key] { return id }
                    let start = SIMD3<Float>(corners[lo]), end = SIMD3<Float>(corners[hi])
                    let u = cell[offsets[lo]], v = cell[offsets[hi]]
                    let pt = xyz + start + (u / (u - v)) * (end - start)
                    let id = Int32(surface.vertices.count)
                    surface.vertices.append(50 * (origin + grid.s * pt))
                    vertices[key] = id
                    return id
                }
                func face(_ a: Int32, _ b: Int32, _ c: Int32, toward: SIMD3<Float>) {
                    let p = surface.vertices[Int(a)], q = surface.vertices[Int(b)], r = surface.vertices[Int(c)]
                    let direction = simd_dot(simd_cross(q-p, r-p), toward)
                    if direction > 0 { surface.faces.append(SIMD3(a,b,c)) }
                    if direction < 0 { surface.faces.append(SIMD3(a,c,b)) }
                }
                for tet in tetrahedra {
                    let inside = tet.filter { cell[offsets[$0]] < 0 }
                    if inside.isEmpty || inside.count == 4 { continue }
                    let outside = tet.filter { cell[offsets[$0]] >= 0 }
                    let toward = SIMD3<Float>(corners[outside[0]] &- corners[inside[0]])
                    if inside.count == 1 {
                        let ids = outside.map { vertex(inside[0], $0) }
                        face(ids[0], ids[1], ids[2], toward: toward)
                    } else if outside.count == 1 {
                        let ids = inside.map { vertex($0, outside[0]) }
                        face(ids[0], ids[1], ids[2], toward: toward)
                    } else {
                        let a = vertex(inside[0], outside[0]), b = vertex(inside[0], outside[1])
                        let c = vertex(inside[1], outside[1]), d = vertex(inside[1], outside[0])
                        face(a,b,c,toward: toward)
                        face(a,c,d,toward: toward)
                    }
                }
            }
        }
    }
    return surface
}
