import Foundation
import Metal

struct EditMetrics: Codable {
    let metalMS: Double
    let meshMS: Double
    let encodeMS: Double
    let nativeMS: Double
    let uncertainTiles: Int
    let totalTiles: Int
    let triangles: Int
    let volumeMM3: Double
    let mountClearanceMM: Double
    let ribGapMM: Double
    let bytes: Int
}

final class Engine {
    let device: MTLDevice
    let queue: MTLCommandQueue
    let dense: MTLComputePipelineState
    let classify: MTLComputePipelineState
    let active: MTLComputePipelineState

    init(shader: String) throws {
        guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else {
            throw LiveError("Metal device unavailable.")
        }
        self.device = device
        self.queue = queue
        let opts = MTLCompileOptions()
        opts.mathMode = .safe
        opts.mathFloatingPointFunctions = .precise
        let library = try device.makeLibrary(source: String(contentsOfFile: shader, encoding: .utf8), options: opts)
        func pipeline(_ name: String) throws -> MTLComputePipelineState {
            guard let fn = library.makeFunction(name: name) else { throw LiveError("Missing Metal kernel \(name).") }
            return try device.makeComputePipelineState(function: fn)
        }
        dense = try pipeline("eval_grid")
        classify = try pipeline("classify_program")
        active = try pipeline("eval_active_grid")
    }

    private func dispatch(_ cmd: MTLCommandBuffer, _ pipeline: MTLComputePipelineState, _ n: Int,
                          bind: (MTLComputeCommandEncoder) -> Void) {
        let encoder = cmd.makeComputeCommandEncoder()!
        encoder.setComputePipelineState(pipeline)
        bind(encoder)
        encoder.dispatchThreads(MTLSize(width: n, height: n, depth: n),
                                threadsPerThreadgroup: MTLSize(width: 8, height: 8, depth: 4))
        encoder.endEncoding()
    }

    func edit(_ program: Program, sparse: Bool) throws -> (EditMetrics, Data) {
        let start = ContinuousClock.now
        var grid = program.grid, cells = program.cells
        let n = Int(grid.n), t = Int(cells.cellsPerAxis), tileCount = t * t * t
        guard let opBuffer = device.makeBuffer(bytes: program.ops, length: MemoryLayout<Op>.stride * program.ops.count),
              let gridBuffer = device.makeBuffer(length: n*n*n*4, options: .storageModeShared),
              let tilesBuffer = device.makeBuffer(length: tileCount, options: .storageModeShared),
              let cmd = queue.makeCommandBuffer() else { throw LiveError("Metal allocation failed.") }
        if sparse {
            dispatch(cmd, classify, t) { e in
                e.setBuffer(opBuffer, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBytes(&cells, length: MemoryLayout<CellParams>.stride, index: 2)
                e.setBuffer(tilesBuffer, offset: 0, index: 3)
            }
            dispatch(cmd, active, n) { e in
                e.setBuffer(opBuffer, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBytes(&cells, length: MemoryLayout<CellParams>.stride, index: 2)
                e.setBuffer(tilesBuffer, offset: 0, index: 3)
                e.setBuffer(gridBuffer, offset: 0, index: 4)
            }
        } else {
            dispatch(cmd, dense, n) { e in
                e.setBuffer(opBuffer, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBuffer(gridBuffer, offset: 0, index: 2)
            }
        }
        cmd.commit()
        cmd.waitUntilCompleted()
        if let error = cmd.error { throw error }
        let computed = ContinuousClock.now
        let samples = gridBuffer.contents().assumingMemoryBound(to: Float.self)
        let tiles = tilesBuffer.contents().assumingMemoryBound(to: Int8.self)
        let mesh = extractSurface(grid: grid, samples: samples, half: Int(cells.hw), tiles: sparse ? tiles : nil)
        let meshed = ContinuousClock.now
        let (bytes, volume) = mesh.encodeSTL()
        if !volume.isFinite || volume <= 0 { throw LiveError("Surface extraction produced an invalid volume.") }
        let finished = ContinuousClock.now
        func ms(_ a: ContinuousClock.Instant, _ b: ContinuousClock.Instant) -> Double {
            let d = a.duration(to: b).components
            return Double(d.seconds) * 1_000 + Double(d.attoseconds) / 1e15
        }
        let uncertain = sparse ? (0..<tileCount).reduce(0) { $0 + (tiles[$1] == 0 ? 1 : 0) } : tileCount
        return (EditMetrics(metalMS: ms(start, computed), meshMS: ms(computed, meshed),
            encodeMS: ms(meshed, finished), nativeMS: ms(start, finished), uncertainTiles: uncertain,
            totalTiles: tileCount, triangles: mesh.faces.count, volumeMM3: volume,
            mountClearanceMM: program.mountClearanceMM, ribGapMM: program.ribGapMM, bytes: bytes.count), bytes)
    }
}
