import SwiftUI

/// Headless self-test: AGENTSYNC_SELFTEST=1 exercises Bridge + JSON decoding without a window.
func runSelfTest() async -> Never {
    let b = Bridge()
    do {
        let all = try await b.list()
        print("list: \(all.count) sessions; agents=\(Set(all.map { $0.source }).sorted())")
        guard let s = all.first(where: { $0.source == "workbuddy" && $0.message_count > 0 }) ?? all.first else { print("FAIL: empty"); exit(1) }
        let d = try await b.show(s)
        print("show: \(s.source) '\(s.title.prefix(20))' messages=\(d.messages.count)")
        try await b.setArchived(s, true)
        let arch = try await b.list(archived: true)
        print("archived after set: \(arch.contains { $0.id == s.id })")
        try await b.setArchived(s, false)
        let back = try await b.list(archived: false)
        print("restored: \(back.contains { $0.id == s.id })")
        let r = try await b.handoff(s, to: "antigravity", mode: "native", cwd: nil)
        print("handoff to read-only target -> ok=\(r.ok) error=\(r.error ?? "-")")
        // Real native handoff through the app's own bridge (small DSH session -> opencode), then clean up.
        if let src = all.first(where: { $0.source == "dsh" && $0.message_count >= 2 && $0.message_count <= 30 }) {
            let h = try await b.handoff(src, to: "opencode", mode: "native", cwd: nil)
            print("native handoff dsh->opencode: ok=\(h.ok) mode=\(h.mode ?? "-") id=\(h.id ?? "-")")
            if let id = h.id {
                let after = try await b.list()
                let item = after.first { $0.source == "opencode" && $0.session_id == id }
                print("visible in opencode list: \(item != nil) msgs=\(item?.message_count ?? -1)")
                print("cleanup: \(await b.cleanup(agent: "opencode", id: id))")
            }
        } else { print("no small dsh session for handoff test") }
        exit(0)
    } catch { print("FAIL: \(error)"); exit(1) }
}

@main
struct AgentSyncApp: App {
    init() {
        if ProcessInfo.processInfo.environment["AGENTSYNC_SELFTEST"] == "1" { Task { await runSelfTest() } }
    }
    @StateObject private var model = AppModel()
    var body: some Scene {
        WindowGroup("Agent Sync") {
            ContentView().environmentObject(model)
                .frame(minWidth: 980, minHeight: 600)
                .task { await model.reload() }
        }
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(after: .sidebar) {
                Button("刷新") { Task { await model.reload() } }.keyboardShortcut("r", modifiers: .command)
                Button("转交会话…") { model.showHandoff = true }.keyboardShortcut("t", modifiers: .command).disabled(model.selection == nil)
                Button("上一个会话") { Task { await model.selectNext(-1) } }.keyboardShortcut(.upArrow, modifiers: .option)
                Button("下一个会话") { Task { await model.selectNext(1) } }.keyboardShortcut(.downArrow, modifiers: .option)
            }
        }
    }
}
