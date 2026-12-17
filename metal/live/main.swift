import Foundation

let args = CommandLine.arguments
guard args.count == 3 else { fatalError("Usage: live-engine <shader> <Lean output directory>") }
let programs = try (0..<17).map { try Program(path: "\(args[2])/rib-\($0).prog") }
let engine = try Engine(shader: args[1], programs: programs)
let encoder = JSONEncoder()
let output = FileHandle.standardOutput
print("ready")
fflush(stdout)
while let line = readLine() {
    do {
        let fields = line.split(separator: " ")
        guard fields.count == 2, let step = Int(fields[0]), programs.indices.contains(step),
              ["sparse", "dense"].contains(fields[1]) else { throw LiveError("Invalid edit request.") }
        let (result, bytes) = try engine.edit(programs[step], sparse: fields[1] == "sparse")
        try output.write(contentsOf: encoder.encode(result))
        try output.write(contentsOf: Data([10]))
        try output.write(contentsOf: bytes)
    } catch {
        try output.write(contentsOf: encoder.encode(["error": String(describing: error)]))
        try output.write(contentsOf: Data([10]))
    }
}
