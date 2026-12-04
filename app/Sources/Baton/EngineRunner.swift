import Foundation

struct EngineError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

/// Runs the Python engine (`python3 -m engine.cli …`) as a subprocess. Every command prints JSON on stdout;
/// `handoff --events` also prints progress lines on stderr, each prefixed with "@@EVENT ".
struct EngineRunner {
    /// Directory that contains the `engine` package.
    let root: String
    let python: String

    /// The only commands the web UI may run.
    static let allowed: Set<String> = ["list", "show", "archive", "history", "handoff", "plugins", "about"]

    init() {
        let env = ProcessInfo.processInfo.environment
        let fm = FileManager.default
        if let r = env["BATON_ROOT"], !r.isEmpty {
            root = r
        } else if let res = Bundle.main.resourcePath, fm.fileExists(atPath: res + "/engine/cli.py") {
            root = res
        } else {
            root = fm.currentDirectoryPath
        }
        let candidates = [env["BATON_PYTHON"],
                          "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
                          "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"].compactMap { $0 }
        python = candidates.first { fm.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3"
    }

    /// A Finder-launched app gets a minimal PATH; the DSH adapter needs `zstd` (Homebrew).
    private func environment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = root
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONDONTWRITEBYTECODE"] = "1" // never write __pycache__ into the signed app bundle
        let base = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        env["PATH"] = (["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"] + [base]).joined(separator: ":")
        return env
    }

    /// Blocking; call from a background queue. Returns stdout. Progress events go to `onEvent`.
    func run(_ args: [String], onEvent: (([String: Any]) -> Void)? = nil) throws -> String {
        guard let cmd = args.first, EngineRunner.allowed.contains(cmd) else {
            throw EngineError(message: "command not allowed: \(args.first ?? "")")
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = ["-m", "engine.cli"] + args
        p.currentDirectoryURL = URL(fileURLWithPath: root)
        p.environment = environment()
        let out = Pipe(), err = Pipe()
        p.standardOutput = out
        p.standardError = err
        let t0 = Date()
        do { try p.run() } catch { throw EngineError(message: "cannot start python (\(python)): \(error.localizedDescription)") }
        let trace = ProcessInfo.processInfo.environment["BATON_TRACE"] == "1"
        defer { if trace { FileHandle.standardError.write(Data(String(format: "[trace] %@ %.2fs\n", args.prefix(3).joined(separator: " "), Date().timeIntervalSince(t0)).utf8)) } }

        // Drain stderr on its own thread so neither pipe can fill up and block the child.
        var other = ""
        let g = DispatchGroup()
        g.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            var buf = Data()
            let fh = err.fileHandleForReading
            func flush(_ line: Data) {
                guard let s = String(data: line, encoding: .utf8) else { return }
                if s.hasPrefix("@@EVENT ") {
                    let json = Data(s.dropFirst(8).utf8)
                    if let o = try? JSONSerialization.jsonObject(with: json) as? [String: Any] { onEvent?(o) }
                } else if other.count < 4000 {
                    other += s + "\n"
                }
            }
            while true {
                let chunk = fh.availableData
                if chunk.isEmpty { break }
                buf.append(chunk)
                while let nl = buf.firstIndex(of: 0x0A) {
                    flush(buf.subdata(in: buf.startIndex..<nl))
                    buf.removeSubrange(buf.startIndex...nl)
                }
            }
            if !buf.isEmpty { flush(buf) }
            g.leave()
        }
        // Read-only commands get a hard limit so a wedged child cannot pile up; handoff writes and is never killed.
        var watchdog: DispatchWorkItem?
        if cmd != "handoff" {
            let w = DispatchWorkItem { if p.isRunning { p.terminate() } }
            DispatchQueue.global().asyncAfter(deadline: .now() + 90, execute: w)
            watchdog = w
        }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        watchdog?.cancel()
        g.wait()
        let text = String(data: data, encoding: .utf8) ?? ""
        // handoff reports failures as JSON on stdout with a non-zero exit, so only treat an empty stdout as fatal.
        if p.terminationStatus != 0 && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            throw EngineError(message: String(other.suffix(1500)).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                              ? "engine exited with status \(p.terminationStatus)" : String(other.suffix(1500)))
        }
        return text
    }
}
