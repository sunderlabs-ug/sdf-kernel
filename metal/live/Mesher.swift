import Foundation
import Metal
import simd

// The live editor's fixed 8³ tiling and grid are checked when loading the
// certified programs. Device buffers live for the full edit session.
struct MeshBuffers {
    let ops, grid, flags, tiles, indirect, offsets, rows, triangles, count: MTLBuffer
    let capacity: UInt32

    init(device: MTLDevice, programs: [Program]) throws {
        guard let first = programs.first, programs.allSatisfy({
            $0.grid.n == first.grid.n && $0.cells.hw == 4 && $0.cells.cellsPerAxis * 8 + 1 == $0.grid.n
        }) else { throw LiveError("The live programs must share one grid of complete 8³ tiles.") }
        let n = Int(first.grid.n), width = n - 1, t = width / 8
        func allocate(_ length: Int, _ mode: MTLResourceOptions = .storageModePrivate) throws -> MTLBuffer {
            guard let buffer = device.makeBuffer(length: length, options: mode) else {
                throw LiveError("Could not allocate \(length) Metal bytes.")
            }
            return buffer
        }
        ops = try allocate(programs.map { $0.ops.count }.max()! * MemoryLayout<Op>.stride, .storageModeShared)
        grid = try allocate(4*n*n*n)
        flags = try allocate(t*t*t)
        tiles = try allocate(4*t*t*t)
        indirect = try allocate(12, .storageModeShared)
        offsets = try allocate(4*width*width*width)
        rows = try allocate(4*width*width)
        // Bounded output arena for this family. The GPU checks the scanned
        // total before scatter and the host rejects overflow, never truncates.
        capacity = UInt32(16 * width * width)
        triangles = try allocate(3 * Int(capacity) * MemoryLayout<SIMD3<Float>>.stride, .storageModeShared)
        count = try allocate(4, .storageModeShared)
    }

    func surface() throws -> Surface {
        let size = count.contents().load(as: UInt32.self)
        guard size > 0, size <= capacity else {
            throw LiveError("Invalid triangle count \(size) for Metal capacity \(capacity).")
        }
        return Surface(points: triangles.contents().assumingMemoryBound(to: SIMD3<Float>.self), count: Int(size))
    }
}

struct Surface {
    let points: UnsafePointer<SIMD3<Float>>
    let count: Int

    func encodeSTL() -> (Data, Double) {
        var bytes = Data(count: 84 + 50 * count)
        var volume = 0.0
        bytes.withUnsafeMutableBytes { (buffer: UnsafeMutableRawBufferPointer) in
            func write(_ point: SIMD3<Float>, _ offset: Int) {
                buffer.storeBytes(of: point.x.bitPattern.littleEndian, toByteOffset: offset, as: UInt32.self)
                buffer.storeBytes(of: point.y.bitPattern.littleEndian, toByteOffset: offset + 4, as: UInt32.self)
                buffer.storeBytes(of: point.z.bitPattern.littleEndian, toByteOffset: offset + 8, as: UInt32.self)
            }
            buffer.storeBytes(of: UInt32(count).littleEndian, toByteOffset: 80, as: UInt32.self)
            for index in 0..<count {
                let a = points[3*index], b = points[3*index+1], c = points[3*index+2]
                let cross = simd_cross(b - a, c - a)
                let row = 84 + 50 * index
                write(cross / simd_length(cross), row)
                write(a, row + 12)
                write(b, row + 24)
                write(c, row + 36)
                volume += Double(simd_dot(a, simd_cross(b, c))) / 6
            }
        }
        return (bytes, volume)
    }
}
