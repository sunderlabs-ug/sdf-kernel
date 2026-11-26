import Foundation

struct LiveError: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}
struct Op { var code: Int32; var a, b, c, d: Float }
struct Grid { var n: UInt32; var ox, oy, oz, s: Float; var nops: UInt32 }
struct CellParams { var hw: UInt32; var cellsPerAxis: UInt32; var threshold: Float }

struct Program {
    var grid: Grid
    var cells: CellParams
    let ops: [Op]
    let mountClearanceMM: Double
    let ribGapMM: Double

    init(path: String) throws {
        let lines = try String(contentsOfFile: path, encoding: .utf8).split(separator: "\n")
        let codes: [Substring: Int32] = ["S": 0, "P": 1, "U": 2, "I": 3, "D": 4, "O": 5]
        var header: [Double] = [], magnitude = 0.0, operations: [Op] = []
        var cutters: [(x: Double, y: Double, r: Double)] = []
        for line in lines {
            let words = line.split(separator: " ")
            let values = try words.dropFirst().map { word in
                guard let bits = UInt64(word) else { throw LiveError("Invalid Lean number.") }
                return Double(bitPattern: bits)
            }
            switch words[0] {
            case "grid": header = values
            case "magnitude": magnitude = values[0]
            default:
                guard let code = codes[words[0]] else { throw LiveError("Unknown Lean opcode.") }
                let v = values.map(Float.init) + [0, 0, 0, 0]
                operations.append(Op(code: code, a: v[0], b: v[1], c: v[2], d: v[3]))
                if code == 0 && operations.count > 1 { cutters.append((values[0], values[1], values[3])) }
            }
        }
        guard header.count == 6, magnitude > 0, cutters.count == 9 else { throw LiveError("Invalid Lean scene.") }
        let n = UInt32(header[0]), half = UInt32(header[5])
        let h = Double(half) * header[4] * sqrt(3)
        grid = Grid(n: n, ox: Float(header[1]), oy: Float(header[2]), oz: Float(header[3]),
                    s: Float(header[4]), nops: UInt32(operations.count))
        cells = CellParams(hw: half, cellsPerAxis: (n - 1) / (2 * half),
                           threshold: Float(h + magnitude * 0x1p-20).nextUp)
        ops = operations
        // The protected end pads begin at x = ±1.08; clearance is measured along X to any cutting sphere.
        mountClearanceMM = 50 * cutters.map { 1.08 - abs($0.x) - $0.r }.min()!
        ribGapMM = 50 * cutters[3...5].flatMap { a in
            (cutters[0...2] + cutters[6...8]).map { b in
                hypot(a.x - b.x, a.y - b.y) - a.r - b.r
            }
        }.min()!
    }
}
