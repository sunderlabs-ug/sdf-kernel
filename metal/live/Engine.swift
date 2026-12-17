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

    let compact, count, scanRows, scanTotal, scatter: MTLComputePipelineState
    let buffers: MeshBuffers

    init(shader: String, programs: [Program]) throws {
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
        compact = try pipeline("compact_tiles")
        count = try pipeline("count_cells")
        scanRows = try pipeline("scan_rows")
        scanTotal = try pipeline("scan_total")
        scatter = try pipeline("scatter_cells")
        buffers = try MeshBuffers(device: device, programs: programs)
    }

    private func march(_ cmd: MTLCommandBuffer, _ program: Program, _ tileCount: Int) throws {
        var grid = program.grid, total = UInt32(tileCount), capacity = buffers.capacity
        var rows = (grid.n - 1) * (grid.n - 1)
        func pass(_ pipeline: MTLComputePipelineState, threads: Int? = nil,
                  _ bind: (MTLComputeCommandEncoder) -> Void) throws {
            guard let e = cmd.makeComputeCommandEncoder() else { throw LiveError("Missing compute encoder.") }
            e.setComputePipelineState(pipeline)
            bind(e)
            if let n = threads {
                e.dispatchThreads(MTLSize(width: n, height: 1, depth: 1),
                                  threadsPerThreadgroup: MTLSize(width: min(256, n), height: 1, depth: 1))
            } else {
                e.dispatchThreadgroups(indirectBuffer: buffers.indirect, indirectBufferOffset: 0,
                                       threadsPerThreadgroup: MTLSize(width: 256, height: 1, depth: 1))
            }
            e.endEncoding()
        }
        func bindCells(_ e: MTLComputeCommandEncoder) {
            e.setBuffer(buffers.tiles, offset: 0, index: 0)
            e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
            e.setBuffer(buffers.grid, offset: 0, index: 2)
            e.setBuffer(buffers.offsets, offset: 0, index: 3)
        }
        try pass(compact, threads: 256) { e in
            e.setBuffer(buffers.flags, offset: 0, index: 0)
            e.setBytes(&total, length: 4, index: 1)
            e.setBuffer(buffers.tiles, offset: 0, index: 2)
            e.setBuffer(buffers.indirect, offset: 0, index: 3)
        }
        try pass(count, bindCells)
        try pass(scanRows, threads: Int(rows)) { e in
            e.setBuffer(buffers.flags, offset: 0, index: 0)
            e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
            e.setBuffer(buffers.offsets, offset: 0, index: 2)
            e.setBuffer(buffers.rows, offset: 0, index: 3)
        }
        try pass(scanTotal, threads: 256) { e in
            e.setBuffer(buffers.rows, offset: 0, index: 0)
            e.setBytes(&rows, length: 4, index: 1)
            e.setBuffer(buffers.count, offset: 0, index: 2)
        }
        try pass(scatter) { e in
            bindCells(e)
            e.setBuffer(buffers.rows, offset: 0, index: 4)
            e.setBuffer(buffers.triangles, offset: 0, index: 5)
            e.setBuffer(buffers.count, offset: 0, index: 6)
            e.setBytes(&capacity, length: 4, index: 7)
        }
    }

    private func dispatch(_ cmd: MTLCommandBuffer, _ pipeline: MTLComputePipelineState, _ n: Int,
                          bind: (MTLComputeCommandEncoder) -> Void) throws {
        guard let encoder = cmd.makeComputeCommandEncoder() else { throw LiveError("Missing compute encoder.") }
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
        guard let cmd = queue.makeCommandBuffer() else { throw LiveError("Missing Metal command buffer.") }
        program.ops.withUnsafeBytes { raw in
            buffers.ops.contents().copyMemory(from: raw.baseAddress!, byteCount: raw.count)
        }
        if sparse {
            try dispatch(cmd, classify, t) { e in
                e.setBuffer(buffers.ops, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBytes(&cells, length: MemoryLayout<CellParams>.stride, index: 2)
                e.setBuffer(buffers.flags, offset: 0, index: 3)
            }
            try dispatch(cmd, active, n) { e in
                e.setBuffer(buffers.ops, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBytes(&cells, length: MemoryLayout<CellParams>.stride, index: 2)
                e.setBuffer(buffers.flags, offset: 0, index: 3)
                e.setBuffer(buffers.grid, offset: 0, index: 4)
            }
        } else {
            guard let blit = cmd.makeBlitCommandEncoder() else { throw LiveError("Missing blit encoder.") }
            blit.fill(buffer: buffers.flags, range: 0..<tileCount, value: 0)
            blit.endEncoding()
            try dispatch(cmd, dense, n) { e in
                e.setBuffer(buffers.ops, offset: 0, index: 0)
                e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
                e.setBuffer(buffers.grid, offset: 0, index: 2)
            }
        }
        try march(cmd, program, tileCount)
        cmd.commit()
        cmd.waitUntilCompleted()
        if let error = cmd.error { throw error }
        let computed = ContinuousClock.now
        let mesh = try buffers.surface()
        let uncertain = Int(buffers.indirect.contents().load(as: UInt32.self)) / 2
        let meshed = ContinuousClock.now
        let (bytes, volume) = mesh.encodeSTL()
        if !volume.isFinite || volume <= 0 { throw LiveError("Surface extraction produced an invalid volume.") }
        let finished = ContinuousClock.now
        func ms(_ a: ContinuousClock.Instant, _ b: ContinuousClock.Instant) -> Double {
            let d = a.duration(to: b).components
            return Double(d.seconds) * 1_000 + Double(d.attoseconds) / 1e15
        }
        return (EditMetrics(metalMS: ms(start, computed), meshMS: ms(computed, meshed),
            encodeMS: ms(meshed, finished), nativeMS: ms(start, finished), uncertainTiles: uncertain,
            totalTiles: tileCount, triangles: mesh.count, volumeMM3: volume,
            mountClearanceMM: program.mountClearanceMM, ribGapMM: program.ribGapMM, bytes: bytes.count), bytes)
    }
}
