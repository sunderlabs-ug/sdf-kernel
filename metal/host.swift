// Runs the float32 Metal SDF kernels on a scene emitted by the Lean reference
// and checks every inside/outside claim against the Lean float64 grid.
// Usage: host <sdf.metal> <out-dir> <scene>...
import Foundation
import Metal

struct Op { var code: Int32; var a, b, c, d: Float }
struct Grid { var n: UInt32; var ox, oy, oz, s: Float; var nops: UInt32 }
struct CellParams { var hw: UInt32; var cellsPerAxis: UInt32; var threshold: Float }

struct Scene {
    var grid: Grid
    var half: UInt32
    var magnitude: Double // bound on |intermediate values|, used for the eps bound
    var ops: [Op]
    var ref: [Double]
}

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(1)
}

func loadScene(dir: String, name: String) -> Scene {
    guard let text = try? String(contentsOfFile: "\(dir)/\(name).prog", encoding: .utf8) else {
        fail("missing \(dir)/\(name).prog")
    }
    var grid = Grid(n: 0, ox: 0, oy: 0, oz: 0, s: 0, nops: 0)
    var half: UInt32 = 0
    var magnitude = 0.0
    var ops: [Op] = []
    let codes: [String: Int32] = ["S": 0, "P": 1, "U": 2, "I": 3, "D": 4, "O": 5]
    for line in text.split(separator: "\n") {
        let f = line.split(separator: " ").map(String.init)
        let x = f.dropFirst().map { Double(bitPattern: UInt64($0)!) } // exact IEEE-754 bits
        switch f[0] {
        case "grid":
            grid = Grid(n: UInt32(x[0]), ox: Float(x[1]), oy: Float(x[2]), oz: Float(x[3]),
                        s: Float(x[4]), nops: 0)
            half = UInt32(x[5])
        case "magnitude": magnitude = x[0]
        default:
            guard let c = codes[f[0]] else { fail("bad op \(f[0])") }
            let v = x.map(Float.init) + [0, 0, 0, 0]
            ops.append(Op(code: c, a: v[0], b: v[1], c: v[2], d: v[3]))
        }
    }
    grid.nops = UInt32(ops.count)
    guard let data = FileManager.default.contents(atPath: "\(dir)/\(name).ref") else {
        fail("missing \(dir)/\(name).ref")
    }
    let count = Int(grid.n) * Int(grid.n) * Int(grid.n)
    guard data.count == count * 8 else { fail("ref size \(data.count) != \(count * 8)") }
    let ref = data.withUnsafeBytes { raw in
        (0..<count).map { Double(bitPattern: UInt64(littleEndian: raw.load(fromByteOffset: $0 * 8, as: UInt64.self))) }
    }
    return Scene(grid: grid, half: half, magnitude: magnitude, ops: ops, ref: ref)
}

let args = CommandLine.arguments
guard args.count >= 4 else { fail("usage: host <sdf.metal> <out-dir> <scene>...") }
guard let device = MTLCreateSystemDefaultDevice() else { fail("no Metal device") }
let opts = MTLCompileOptions()
opts.mathMode = .safe // no fast-math: IEEE float32 semantics for the bound
opts.mathFloatingPointFunctions = .precise
let source = try! String(contentsOfFile: args[1], encoding: .utf8)
let library: MTLLibrary
do { library = try device.makeLibrary(source: source, options: opts) } catch { fail("\(error)") }
func pipeline(_ name: String) -> MTLComputePipelineState {
    try! device.makeComputePipelineState(function: library.makeFunction(name: name)!)
}
let evalPSO = pipeline("eval_grid"), classifyPSO = pipeline("classify_cells")
let queue = device.makeCommandQueue()!

func dispatch(_ pso: MTLComputePipelineState, _ n: Int, _ bind: (MTLComputeCommandEncoder) -> Void) {
    let cb = queue.makeCommandBuffer()!
    let enc = cb.makeComputeCommandEncoder()!
    enc.setComputePipelineState(pso)
    bind(enc)
    enc.dispatchThreads(MTLSize(width: n, height: n, depth: n),
                        threadsPerThreadgroup: MTLSize(width: 8, height: 8, depth: 4))
    enc.endEncoding()
    cb.commit()
    cb.waitUntilCompleted()
    if let e = cb.error { fail("GPU error: \(e)") }
}

print("scene        max|f32-f64|  eps_bound  margin  outside  inside  unsure  violations")
for name in args[3...] {
    let sc = loadScene(dir: args[2], name: name)
    var grid = sc.grid
    let n = Int(grid.n), count = n * n * n
    let opsBuf = device.makeBuffer(bytes: sc.ops, length: MemoryLayout<Op>.stride * sc.ops.count)!
    let sdfBuf = device.makeBuffer(length: count * 4, options: .storageModeShared)!
    dispatch(evalPSO, n) { e in
        e.setBuffer(opsBuf, offset: 0, index: 0)
        e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
        e.setBuffer(sdfBuf, offset: 0, index: 2)
    }
    let gpu = sdfBuf.contents().bindMemory(to: Float.self, capacity: count)
    var maxErr = 0.0
    for i in 0..<count { maxErr = max(maxErr, abs(Double(gpu[i]) - sc.ref[i])) }

    // Candidate budget. verify_margin.py checks it for every cell center.
    let u = 0x1p-24
    let epsBound = 16 * u * sc.magnitude

    let half = Int(sc.half), cells = (n - 1) / (2 * half)
    let hExact = Double(half) * Double(grid.s) * 3.0.squareRoot()
    for eps in [0.0, epsBound] {
        let threshold = Float(hExact + eps).nextUp
        var cp = CellParams(hw: sc.half, cellsPerAxis: UInt32(cells), threshold: threshold)
        let outBuf = device.makeBuffer(length: cells * cells * cells, options: .storageModeShared)!
        dispatch(classifyPSO, cells) { e in
            e.setBuffer(sdfBuf, offset: 0, index: 0)
            e.setBytes(&grid, length: MemoryLayout<Grid>.stride, index: 1)
            e.setBytes(&cp, length: MemoryLayout<CellParams>.stride, index: 2)
            e.setBuffer(outBuf, offset: 0, index: 3)
        }
        let cls = outBuf.contents().bindMemory(to: Int8.self, capacity: cells * cells * cells)
        var outside = 0, inside = 0, unsure = 0, violations = 0
        for cz in 0..<cells { for cy in 0..<cells { for cx in 0..<cells {
            let r = cls[(cz * cells + cy) * cells + cx]
            if r == 0 { unsure += 1; continue }
            if r > 0 { outside += 1 } else { inside += 1 }
            // Check the claim at every reference vertex inside the cell cube.
            let base = (cx * 2 * half, cy * 2 * half, cz * 2 * half)
            var bad = false
            for k in 0...(2 * half) where !bad { for j in 0...(2 * half) where !bad { for i in 0...(2 * half) {
                let v = sc.ref[((base.2 + k) * n + base.1 + j) * n + base.0 + i]
                if (r > 0 && v <= 0) || (r < 0 && v >= 0) { bad = true; break }
            } } }
            if bad { violations += 1 }
        } } }
        let label = name.padding(toLength: 12, withPad: " ", startingAt: 0)
        print(String(format: "%@ %12.3e %10.3e %7@ %8d %7d %7d %11d", label, maxErr, epsBound,
                     eps == 0 ? "none" : "eps", outside, inside, unsure, violations))
        if eps > 0 {
            print("threshold \(name) \(threshold.bitPattern)")
            if violations > 0 { fail("margin run violated the reference signs for \(name)") }
        }
    }
}
