import SwiftUI
import AppKit

// Native SwiftUI only: system controls, system fonts, semantic colors.

// MARK: - Small shared pieces

struct AgentTag: View {
    let agent: String
    var body: some View {
        Label {
            Text(agentDisplayName(agent))
        } icon: {
            Image(systemName: "circle.fill").font(.system(size: 7)).foregroundStyle(agentColor(agent))
        }
        .font(.caption)
    }
}

// MARK: - Root

struct ContentView: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        NavigationSplitView {
            SessionList().navigationSplitViewColumnWidth(min: 320, ideal: 380, max: 520)
        } detail: {
            if let s = m.selection { DetailView(s: s) }
            else { EmptyState(icon: "bubble.left.and.bubble.right", text: "选择一个会话") }
        }
        .searchable(text: $m.search, placement: .toolbar, prompt: "搜索会话标题或路径")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Menu {
                    ForEach(m.quickPaths, id: \.self) { p in
                        Button(displayPath(p)) { m.search = (m.search == p) ? "" : p }
                    }
                    if !m.search.isEmpty {
                        Divider()
                        Button("清除过滤") { m.search = "" }
                    }
                } label: { Label("常用目录", systemImage: "folder") }
                .disabled(m.quickPaths.isEmpty)
                .help("按常用工作目录过滤")
            }
            ToolbarItem(placement: .primaryAction) {
                Button { Task { await m.reload() } } label: { Label("刷新", systemImage: "arrow.clockwise") }
                    .help("刷新会话列表  ⌘R")
            }
        }
        .sheet(isPresented: $m.showHandoff) {
            if let s = m.selection { HandoffSheet(s: s) }
        }
        .onChange(of: m.selectedID) { id in
            guard id != m.selection?.id else { return }
            let item = m.sessions.first { $0.id == id }
            Task { await m.select(item) }
        }
        .alert("出错了", isPresented: Binding(get: { m.errorText != nil }, set: { if !$0 { m.errorText = nil } })) {
            Button("好") { m.errorText = nil }
        } message: { Text(m.errorText ?? "") }
    }
}

// MARK: - Agent logo strip

struct AgentStrip: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        HStack(spacing: 6) {
            chip(nil)
            ForEach(allAgents, id: \.self) { chip($0) }
        }
        .padding(.horizontal, 10).padding(.vertical, 8)
    }

    private func chip(_ a: String?) -> some View {
        let on = m.agentFilter == a
        let n = a.map { name in m.count(agent: name) } ?? m.sessions.count
        return Button { m.agentFilter = a } label: {
            VStack(spacing: 3) {
                if let a, let img = agentIcon(a) {
                    Image(nsImage: img).resizable().interpolation(.high).frame(width: 26, height: 26)
                } else {
                    Image(systemName: a == nil ? "square.stack.3d.up.fill" : "app.dashed")
                        .font(.system(size: 20)).frame(width: 26, height: 26)
                }
                Text("\\(n)").font(.caption2).monospacedDigit().foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity).padding(.vertical, 5)
            .background(on ? Color.accentColor.opacity(0.18) : Color.clear, in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(on ? Color.accentColor : Color.clear, lineWidth: 1.5))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(a.map { name in agentDisplayName(name) + (name == "antigravity" ? "(只读来源)" : "") } ?? "全部 Agent")
    }
}

// MARK: - Session list

struct SessionList: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        List(m.visible, selection: $m.selectedID) { s in
            SessionRow(s: s).tag(s.id)
                .contextMenu { Button(s.archived ? "取消归档" : "归档") { Task { await m.toggleArchive(s) } } }
        }
        .listStyle(.inset)
        .overlay {
            if m.loading && m.sessions.isEmpty {
                ProgressView("读取会话…").controlSize(.small)
            } else if m.visible.isEmpty {
                EmptyState(icon: m.search.isEmpty ? "tray" : "magnifyingglass",
                           text: m.search.isEmpty ? "没有会话" : "没有匹配“\(m.search)”的会话")
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            AgentStrip().background(.bar)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            HStack {
                Text("\(m.visible.count) 个会话").font(.caption).foregroundStyle(.secondary)
                Spacer()
                if m.loading { ProgressView().controlSize(.mini) }
            }
            .padding(.horizontal, 12).padding(.vertical, 6)
            .background(.bar)
        }
    }
}

struct SessionRow: View {
    let s: SessionItem

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(s.title.isEmpty ? "(无标题)" : s.title)
                .fontWeight(.medium).lineLimit(2)
            HStack(spacing: 8) {
                AgentTag(agent: s.source)
                Text("\(s.message_count) 轮")
                if s.native_archived == true && !s.archived {
                    Label("原端已归档", systemImage: "archivebox").labelStyle(.titleAndIcon)
                        .help("在原 agent 中已归档(与本工具的归档无关)")
                }
                if s.archived { Image(systemName: "archivebox.fill").help("已归档") }
                Spacer()
                if let d = s.updated { Text(Fmt.short(d)) }
            }
            .font(.caption).foregroundStyle(.secondary)
            if !s.cwd.isEmpty {
                Text(displayPath(s.cwd)).font(.caption2).foregroundStyle(.tertiary)
                    .lineLimit(1).truncationMode(.head)
            }
        }.padding(.vertical, 3).opacity(s.archived ? 0.55 : 1)
    }
}

// MARK: - Detail

struct DetailView: View {
    @EnvironmentObject var m: AppModel
    let s: SessionItem

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    AgentTag(agent: s.source)
                    Text("\(s.message_count) 轮").font(.caption).foregroundStyle(.secondary)
                    if let d = s.updated {
                        Text("更新于 \(Fmt.full.string(from: d))").font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button { Task { await m.toggleArchive(s) } } label: {
                        Label(s.archived ? "取消归档" : "归档", systemImage: s.archived ? "tray.and.arrow.up" : "archivebox")
                    }
                    .keyboardShortcut("e", modifiers: .command)
                    Button { m.showHandoff = true } label: {
                        Label("转交…", systemImage: "arrow.left.arrow.right")
                    }
                    .buttonStyle(.borderedProminent)
                    .help("把这个会话转交给另一个 Agent  ⌘T")
                }
                Text(s.title.isEmpty ? "(无标题)" : s.title)
                    .font(.title2).bold().lineLimit(2).textSelection(.enabled)
                if !s.cwd.isEmpty {
                    Label(displayPath(s.cwd), systemImage: "folder")
                        .font(.system(.callout, design: .monospaced)).foregroundStyle(.secondary)
                        .textSelection(.enabled).lineLimit(1).truncationMode(.head)
                }
            }.padding(16)
            Divider()
            HStack(spacing: 16) {
                Toggle("显示推理过程", isOn: $m.showReasoning)
                Toggle("显示工具调用", isOn: $m.showTools)
                Spacer()
            }
            .toggleStyle(.checkbox).font(.callout)
            .padding(.horizontal, 16).padding(.vertical, 8)
            Divider()
            ScrollView {
                if let d = m.detail {
                    LazyVStack(alignment: .leading, spacing: 16) {
                        ForEach(Array(d.messages.enumerated()), id: \.offset) { i, msg in
                            MessageView(msg: msg, index: i + 1, agent: s.source,
                                        showReasoning: m.showReasoning, showTools: m.showTools)
                        }
                    }.padding(16).textSelection(.enabled)
                } else { ProgressView().padding(40).frame(maxWidth: .infinity) }
            }
        }
    }
}

struct MessageView: View {
    // Plain values instead of @EnvironmentObject: otherwise every @Published change on AppModel re-renders every message.
    let msg: SessionDetail.Message
    let index: Int
    let agent: String
    let showReasoning: Bool
    let showTools: Bool
    var isUser: Bool { msg.role == "user" }

    private var blocks: [SessionDetail.Block] {
        msg.blocks.filter { b in
            switch b.kind {
            case "text": return true
            case "reasoning": return showReasoning
            case "tool": return showTools
            default: return false
            }
        }
    }

    var body: some View {
        VStack(alignment: isUser ? .trailing : .leading, spacing: 4) {
            HStack(spacing: 6) {
                Text(isUser ? "你" : "\(agentDisplayName(agent)) 助手").fontWeight(.semibold)
                if !isUser, let mod = msg.model, !mod.isEmpty { Text(mod).foregroundStyle(.secondary) }
                Text(meta).foregroundStyle(.tertiary)
            }.font(.caption)
            if !blocks.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(blocks.enumerated()), id: \.offset) { _, b in block(b) }
                }
                .padding(12)
                .background(isUser ? Color.accentColor.opacity(0.15) : Color(nsColor: .controlBackgroundColor),
                            in: RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color(nsColor: .separatorColor), lineWidth: isUser ? 0 : 1))
            }
        }
        .frame(maxWidth: .infinity, alignment: isUser ? .trailing : .leading)
    }

    private var meta: String {
        var t = "#\(index)"
        if let d = msg.time { t += " · " + Fmt.hms.string(from: d) }
        return t
    }

    @ViewBuilder private func block(_ b: SessionDetail.Block) -> some View {
        switch b.kind {
        case "text":
            RichText(text: b.text)
        case "reasoning":
            GroupBox {
                Text(String(b.text.prefix(1500))).font(.callout).foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } label: { Label("推理过程", systemImage: "brain").font(.caption) }
        case "tool":
            let status = b.tool?.status ?? "completed"
            HStack(spacing: 6) {
                Image(systemName: status == "error" ? "xmark.circle.fill" : (status == "pending" ? "clock" : "checkmark.circle.fill"))
                    .foregroundStyle(status == "error" ? Color.red : (status == "pending" ? Color.secondary : Color.green))
                Text(b.tool?.name ?? "tool").font(.system(.callout, design: .monospaced))
                Spacer()
                Text(status).font(.caption).foregroundStyle(.secondary)
            }
        default:
            EmptyView()
        }
    }
}

/// Plain text with fenced ``` code blocks.
struct RichText: View {
    let text: String
    var body: some View {
        let segs = Array(String(text.prefix(4000)).components(separatedBy: "```").enumerated())
        VStack(alignment: .leading, spacing: 8) {
            ForEach(segs, id: \.offset) { i, seg in
                if i % 2 == 1 {
                    CodeBlock(raw: seg)
                } else {
                    let t = seg.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !t.isEmpty {
                        Text(t).frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
        }
    }
}

struct CodeBlock: View {
    let raw: String

    private var parts: (lang: String, code: String) {
        if let nl = raw.firstIndex(of: "\n") {
            let first = raw[..<nl].trimmingCharacters(in: .whitespaces)
            if first.count <= 20 && !first.contains(" ") {
                return (first, String(raw[raw.index(after: nl)...]).trimmingCharacters(in: .newlines))
            }
        }
        return ("", raw.trimmingCharacters(in: .newlines))
    }

    var body: some View {
        let p = parts
        GroupBox {
            ScrollView(.horizontal) {
                Text(p.code).font(.system(.callout, design: .monospaced))
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        } label: {
            HStack {
                Text(p.lang.isEmpty ? "代码" : p.lang).font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(p.code, forType: .string)
                } label: { Label("复制", systemImage: "doc.on.doc") }
                    .buttonStyle(.borderless).controlSize(.small)
            }
        }
    }
}

// MARK: - Handoff

struct HandoffSheet: View {
    @EnvironmentObject var m: AppModel
    @Environment(\.dismiss) private var dismiss
    let s: SessionItem
    var targets: [String] { writableAgents.filter { $0 != s.source } }
    var modeHint: String {
        m.mode == .native ? "写入目标自己的存储,可在目标里直接 resume" : "在目标里新建会话,把原对话作为上下文放进去(兜底)"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("转交会话").font(.headline)
            Text(s.title.isEmpty ? "(无标题)" : s.title).foregroundStyle(.secondary).lineLimit(2)
            Form {
                LabeledContent("来源") { AgentTag(agent: s.source) }
                Picker("转交到", selection: $m.target) { ForEach(targets, id: \.self) { Text(agentDisplayName($0)).tag($0) } }
                Picker("方式", selection: $m.mode) { ForEach(HandoffMode.allCases) { Text($0.rawValue).tag($0) } }
                    .pickerStyle(.segmented)
                TextField("工作目录", text: $m.overrideCwd, prompt: Text("留空沿用原目录"))
            }.formStyle(.grouped)
            Text(modeHint).font(.caption).foregroundStyle(.secondary)
            if s.source == "antigravity" {
                Text("Antigravity 为只读来源:可转交给其他 agent,不能作为目标。").font(.caption).foregroundStyle(.secondary)
            }
            if let r = m.lastResult {
                if r.ok {
                    VStack(alignment: .leading, spacing: 2) {
                        Label("已写入 \(agentDisplayName(m.target)):\(r.mode == "native" ? "原生会话" : "注入上下文")", systemImage: "checkmark.circle.fill")
                            .foregroundStyle(.green)
                        if let n = r.note, !n.isEmpty { Text(n).font(.caption).foregroundStyle(.secondary) }
                        if let id = r.id { Text("新会话 ID:\(id)").font(.system(.caption2, design: .monospaced)).foregroundStyle(.secondary).textSelection(.enabled) }
                    }
                } else {
                    VStack(alignment: .leading, spacing: 6) {
                        Label(r.error ?? "失败", systemImage: "xmark.octagon.fill").foregroundStyle(.red)
                        if m.mode == .native {
                            Button { Task { await m.retryAsInject() } } label: { Label("改用注入上下文重试", systemImage: "arrow.triangle.2.circlepath") }
                        }
                    }
                }
            }
            HStack {
                Spacer()
                Button("关闭") { dismiss() }.keyboardShortcut(.cancelAction)
                Button { Task { await m.handoff() } } label: {
                    if m.handingOff { HStack(spacing: 6) { ProgressView().controlSize(.small); Text("转交中…") } }
                    else { Text("转交到 \(agentDisplayName(m.target))") }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(m.handingOff || m.detail == nil)
            }
        }
        .padding(20).frame(width: 460)
    }
}
