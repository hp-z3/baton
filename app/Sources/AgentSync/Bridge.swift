import Foundation

enum BridgeError: LocalizedError {
    case failed(String)
    var errorDescription: String? { if case .failed(let s) = self { return s }; return nil }
}

/// Talks to the Python engine (`python3 -m engine.cli`) over a subprocess; every command prints JSON.
final class Bridge: @unchecked Sendable {
    let engineRoot: String   // directory that contains the `engine` package
    let python: String

    init() {
        // Bundled: <App>.app/Contents/Resources/ (contains engine/). Dev: AGENTSYNC_ROOT or the repo path.
        let env = ProcessInfo.processInfo.environment
        if let r = env["AGENTSYNC_ROOT"] { engineRoot = r }
        else if let res = Bundle.main.resourcePath, FileManager.default.fileExists(atPath: res + "/engine/cli.py") { engineRoot = res }
        else { engineRoot = FileManager.default.currentDirectoryPath }
        let candidates = [env["AGENTSYNC_PYTHON"], "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
                          "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"].compactMap { $0 }
        python = candidates.first { FileManager.default.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3"
    }

    private func run(_ args: [String]) async throws -> Data {
        try await withCheckedThrowingContinuation { cont in
            DispatchQueue.global(qos: .userInitiated).async {
                let p = Process()
                p.executableURL = URL(fileURLWithPath: self.python)
                p.arguments = ["-m", "engine.cli"] + args
                p.currentDirectoryURL = URL(fileURLWithPath: self.engineRoot)
                var env = ProcessInfo.processInfo.environment
                env["PYTHONPATH"] = self.engineRoot
                env["PYTHONIOENCODING"] = "utf-8"
                p.environment = env
                let out = Pipe(), err = Pipe()
                p.standardOutput = out; p.standardError = err
                do { try p.run() } catch { cont.resume(throwing: BridgeError.failed("cannot start python: \(error)")); return }
                // Drain stderr concurrently so a chatty child cannot block on a full pipe.
                var errData = Data()
                let g = DispatchGroup(); g.enter()
                DispatchQueue.global().async { errData = err.fileHandleForReading.readDataToEndOfFile(); g.leave() }
                let data = out.fileHandleForReading.readDataToEndOfFile()
                g.wait(); p.waitUntilExit()
                // handoff reports failures as JSON on stdout with a non-zero exit; let the caller decode it.
                if p.terminationStatus != 0 && data.isEmpty {
                    cont.resume(throwing: BridgeError.failed(String(data: errData, encoding: .utf8) ?? "engine failed"))
                } else { cont.resume(returning: data) }
            }
        }
    }

    func list(archived: Bool? = nil) async throws -> [SessionItem] {
        var a = ["list", "--limit", "1000"]
        if let archived { a += ["--archived", archived ? "1" : "0"] }
        return try JSONDecoder().decode([SessionItem].self, from: try await run(a))
    }

    func show(_ s: SessionItem) async throws -> SessionDetail {
        try JSONDecoder().decode(SessionDetail.self, from: try await run(["show", s.source, s.session_id]))
    }

    func setArchived(_ s: SessionItem, _ flag: Bool) async throws {
        _ = try await run(["archive", s.source, s.session_id, flag ? "1" : "0"])
    }

    func handoff(_ s: SessionItem, to dst: String, mode: String, cwd: String?) async throws -> HandoffResult {
        var a = ["handoff", s.source, s.session_id, dst, "--mode", mode]
        if let cwd, !cwd.isEmpty { a += ["--cwd", cwd] }
        return try JSONDecoder().decode(HandoffResult.self, from: try await run(a))
    }

    /// Test helper: remove a session we wrote (calls the writer's delete()).
    func cleanup(agent: String, id: String) async -> Bool {
        let code = "from engine.writers import \(agent)_writer as w; w.delete('\(id)')"
        return await withCheckedContinuation { cont in
            DispatchQueue.global().async {
                let p = Process()
                p.executableURL = URL(fileURLWithPath: self.python)
                p.arguments = ["-c", code]
                p.currentDirectoryURL = URL(fileURLWithPath: self.engineRoot)
                p.environment = ProcessInfo.processInfo.environment.merging(["PYTHONPATH": self.engineRoot]) { $1 }
                do { try p.run(); p.waitUntilExit(); cont.resume(returning: p.terminationStatus == 0) } catch { cont.resume(returning: false) }
            }
        }
    }
}
