import SwiftUI

enum HandoffMode: String, CaseIterable, Identifiable {
    case native, inject
    var id: String { rawValue }
    var cli: String { rawValue }
    var title: String { self == .native ? "原生模式 (Native)" : "注入模式 (Injection)" }
    var badge: String { self == .native ? "推荐" : "兜底方案" }
    var caption: String { self == .native ? "100% 结构化会话 resume" : "通用上下文填充" }
    var detail: String {
        switch self {
        case .native: return "直接写入目标 Agent 自身的本地存储。在目标里像自己原本的会话一样接着聊,保留轮次与元数据。"
        case .inject: return "在目标新建会话,把原对话清洗后作为上下文注入首轮。原生写入失败时可无缝改用此模式。"
        }
    }
}

/// Sidebar library views. Local archive is our own flag; native archive is the source agent's.
enum LibraryFilter: String, CaseIterable, Identifiable {
    case active = "活跃会话"
    case archived = "本地已归档"
    case nativeArchived = "原 Agent 已归档"
    var id: String { rawValue }
    var icon: String {
        switch self {
        case .active: return "tray.full"
        case .archived: return "archivebox"
        case .nativeArchived: return "clock.arrow.circlepath"
        }
    }
    var iconColor: Color {
        switch self {
        case .active: return MacTheme.accent
        case .archived: return .purple
        case .nativeArchived: return .secondary
        }
    }
    /// Short tag shown in the list header, e.g. "598 个会话 (活跃)".
    var tag: String {
        switch self {
        case .active: return "活跃"
        case .archived: return "已归档"
        case .nativeArchived: return "原端已归档"
        }
    }
}

enum SessionSort: String, CaseIterable, Identifiable {
    case updated = "按更新时间"
    case rounds = "按对话轮数"
    case path = "按工作目录"
    var id: String { rawValue }
}

/// Handoff sheet state machine: form -> executing -> done / failed (failed can retry as inject).
enum HandoffState {
    case form, executing, done(HandoffResult), failed(String)
}

@MainActor
final class AppModel: ObservableObject {
    let bridge = Bridge()

    @Published var sessions: [SessionItem] = [] { didSet { recomputeAll() } }
    @Published var agentSelection: Set<String> = Set(allAgents) { didSet { refilter(); ensureSelection() } }
    @Published var library: LibraryFilter = .active { didSet { refilter(); ensureSelection() } }
    @Published var sort: SessionSort = .updated { didSet { refilter() } }
    @Published var pathFilter: String? = nil { didSet { refilter(); ensureSelection() } }
    @Published var search = "" { didSet { refilter() } }
    @Published private(set) var visible: [SessionItem] = []
    @Published private(set) var quickPaths: [String] = []
    private var agentCounts: [String: Int] = [:]
    private var libraryCounts: [LibraryFilter: Int] = [:]
    @Published var selection: SessionItem?
    @Published var selectedID: String?   // loading is triggered via onChange (no work in the setter)
    @Published var detail: SessionDetail?
    @Published var loading = false
    @Published var lastReload: Date?
    @Published var errorText: String?

    // detail view options
    @Published var showReasoning = true
    @Published var showTools = true

    // handoff form + state
    @Published var target = "dsh"
    @Published var mode: HandoffMode = .native
    @Published var overrideCwd = ""
    @Published var handoffState: HandoffState = .form
    @Published var showHandoff = false

    // transient toast (copy confirmations etc.)
    @Published var toast: String?
    private var toastTask: Task<Void, Never>?

    // MARK: - Filtering

    private func inLibrary(_ s: SessionItem) -> Bool {
        switch library {
        case .active: return !s.archived
        case .archived: return s.archived
        case .nativeArchived: return s.native_archived == true
        }
    }

    private func refilter() {
        let q = search, sel = agentSelection, path = pathFilter
        var r = sessions.filter { s in
            guard inLibrary(s), sel.contains(s.source) else { return false }
            if let path, !s.cwd.hasPrefix(path) { return false }
            return q.isEmpty || s.title.localizedCaseInsensitiveContains(q) || s.cwd.localizedCaseInsensitiveContains(q)
        }
        switch sort {
        case .updated: r.sort { ($0.updated_ms ?? 0) > ($1.updated_ms ?? 0) }
        case .rounds: r.sort { ($0.message_count, $0.updated_ms ?? 0) > ($1.message_count, $1.updated_ms ?? 0) }
        case .path: r.sort { ($0.cwd, -($0.updated_ms ?? 0)) < ($1.cwd, -($1.updated_ms ?? 0)) }
        }
        visible = r
    }

    /// After a structural filter change (library / agents / path), keep the detail pane in sync:
    /// select the first row when the current selection fell out of the list.
    private func ensureSelection() {
        guard let id = selectedID, visible.contains(where: { $0.id == id }), !visible.isEmpty else {
            Task { await select(visible.first) }
            return
        }
    }

    private func recomputeAll() {
        var agents: [String: Int] = [:], dirs: [String: Int] = [:]
        var libs: [LibraryFilter: Int] = [.active: 0, .archived: 0, .nativeArchived: 0]
        for s in sessions {
            agents[s.source, default: 0] += 1
            if !s.archived { libs[.active, default: 0] += 1 }
            if s.archived { libs[.archived, default: 0] += 1 }
            if s.native_archived == true { libs[.nativeArchived, default: 0] += 1 }
            if !s.cwd.isEmpty { dirs[s.cwd, default: 0] += 1 }
        }
        agentCounts = agents
        libraryCounts = libs
        quickPaths = dirs.sorted { $0.value > $1.value }.prefix(5).map { $0.key }
        refilter()
    }

    func count(agent: String) -> Int { agentCounts[agent] ?? 0 }
    func count(_ lib: LibraryFilter) -> Int { libraryCounts[lib] ?? 0 }

    func toggleAgent(_ a: String) {
        if agentSelection.contains(a) { agentSelection.remove(a) } else { agentSelection.insert(a) }
    }

    // MARK: - Loading

    func reload() async {
        loading = true
        do { sessions = try await bridge.list(); errorText = nil; lastReload = Date() }
        catch { errorText = error.localizedDescription }
        // Let the view finish applying the new rows before we touch selection / loading.
        await Task.yield()
        loading = false
        if let s = selection, !sessions.contains(where: { $0.id == s.id }) { await select(nil) }
    }

    func select(_ s: SessionItem?) async {
        selection = s; selectedID = s?.id; detail = nil
        guard let s else { return }
        if !writableAgents.contains(target) || target == s.source { target = defaultTarget(for: s) }
        do { let d = try await bridge.show(s); if selection?.id == s.id { detail = d } }
        catch { errorText = error.localizedDescription }
    }

    func toggleArchive(_ s: SessionItem) async {
        do {
            try await bridge.setArchived(s, !s.archived)
            if let i = sessions.firstIndex(where: { $0.id == s.id }) {
                let o = sessions[i]
                sessions[i] = SessionItem(source: o.source, session_id: o.session_id, title: o.title, cwd: o.cwd,
                                          created_ms: o.created_ms, updated_ms: o.updated_ms,
                                          native_archived: o.native_archived, message_count: o.message_count,
                                          archived: !o.archived)
                if selection?.id == s.id { selection = sessions[i] }
                showToast(s.archived ? "已取消归档" : "已归档,可在「本地已归档」中查看")
            }
        } catch { errorText = error.localizedDescription }
    }

    // MARK: - Handoff

    func defaultTarget(for s: SessionItem) -> String { writableAgents.first { $0 != s.source } ?? "opencode" }

    func targets(for s: SessionItem) -> [String] { writableAgents.filter { $0 != s.source } }

    /// ⌘T / toolbar button: open the sheet with the full form.
    func openHandoff() {
        guard let s = selection else { return }
        if !writableAgents.contains(target) || target == s.source { target = defaultTarget(for: s) }
        mode = .native; overrideCwd = ""; handoffState = .form; showHandoff = true
    }

    /// Bottom-bar one-click handoff: default target, native mode, sheet shows progress and result.
    func quickHandoff() async {
        guard let s = selection else { return }
        target = defaultTarget(for: s); mode = .native; overrideCwd = ""
        showHandoff = true
        await handoff()
    }

    func handoff() async {
        guard let s = selection else { return }
        handoffState = .executing
        do {
            let r = try await bridge.handoff(s, to: target, mode: mode.cli, cwd: overrideCwd.isEmpty ? nil : overrideCwd)
            if r.ok { handoffState = .done(r); await reload() }
            else { handoffState = .failed(r.error ?? "未知错误") }
        } catch { handoffState = .failed(error.localizedDescription) }
    }

    /// One-click fallback after a failed native handoff.
    func retryAsInject() async {
        mode = .inject
        await handoff()
    }

    // MARK: - Navigation & toast

    func selectNext(_ delta: Int) async {
        let list = visible
        guard !list.isEmpty else { return }
        let idx = list.firstIndex { $0.id == selectedID } ?? (delta > 0 ? -1 : list.count)
        let n = min(max(idx + delta, 0), list.count - 1)
        await select(list[n])
    }

    func showToast(_ text: String) {
        toast = text
        toastTask?.cancel()
        toastTask = Task {
            try? await Task.sleep(nanoseconds: 1_800_000_000)
            if !Task.isCancelled { toast = nil }
        }
    }
}
