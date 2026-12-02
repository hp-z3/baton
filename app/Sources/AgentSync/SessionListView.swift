import SwiftUI

/// Column 2: session list with header (count, filter tag, sort), path filter chip and shortcut hints.
struct SessionListView: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            list
            Divider()
            footer
        }
    }

    private var header: some View {
        VStack(spacing: 0) {
            HStack(spacing: 4) {
                Text("\(m.visible.count)").font(.system(size: 12, weight: .bold))
                Text("个会话").font(.system(size: 12)).foregroundStyle(.secondary)
                Text("(\(m.library.tag))").font(.system(size: 10, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
                Spacer()
                Menu {
                    Picker("排序", selection: $m.sort) {
                        ForEach(SessionSort.allCases) { Text($0.rawValue).tag($0) }
                    }
                } label: {
                    Label(m.sort.rawValue, systemImage: "arrow.up.arrow.down")
                        .font(.system(size: 11)).labelStyle(.titleAndIcon)
                }
                .menuStyle(.borderlessButton).fixedSize()
            }
            .padding(.horizontal, 12).padding(.vertical, 8)
            if let p = m.pathFilter {
                HStack(spacing: 6) {
                    Image(systemName: "folder").font(.system(size: 10))
                    Text(displayPath(p)).font(.system(size: 10, design: .monospaced)).lineLimit(1).truncationMode(.head)
                    Button { m.pathFilter = nil } label: {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 10)).foregroundStyle(.secondary)
                    }.buttonStyle(.borderless)
                    Spacer()
                }
                .foregroundStyle(MacTheme.accent)
                .padding(.horizontal, 12).padding(.bottom, 8)
            }
        }
        .background(.bar)
    }

    private var list: some View {
        List(m.visible, selection: $m.selectedID) { s in
            SessionRow(s: s, selected: m.selectedID == s.id)
                .tag(s.id)
                .listRowBackground(m.selectedID == s.id ? MacTheme.accent : nil)
                .contextMenu {
                    Button { m.openHandoff() } label: { Label("转交至其他 Agent…", systemImage: "arrow.left.arrow.right") }
                    Divider()
                    Button(s.archived ? "取消归档" : "归档") { Task { await m.toggleArchive(s) } }
                }
        }
        .listStyle(.inset)
        .overlay {
            if m.loading && m.sessions.isEmpty {
                ProgressView("读取会话…").controlSize(.small)
            } else if m.visible.isEmpty {
                EmptyState(icon: emptyIcon, text: emptyText)
            }
        }
    }

    private var emptyIcon: String {
        if !m.search.isEmpty { return "magnifyingglass" }
        if m.agentSelection.isEmpty { return "checkmark.square" }
        return m.library == .active ? "tray" : m.library.icon
    }

    private var emptyText: String {
        if !m.search.isEmpty { return "没有匹配“\(m.search)”的会话" }
        if m.agentSelection.isEmpty { return "未选择任何来源 Agent" }
        if m.pathFilter != nil { return "该目录下没有会话" }
        switch m.library {
        case .active: return "没有活跃会话"
        case .archived: return "没有已归档会话"
        case .nativeArchived: return "没有原端已归档会话"
        }
    }

    private var footer: some View {
        HStack {
            Text("↑/↓ 切换选中")
            Spacer()
            Text("⌘T 转交 · ⌘E 归档")
        }
        .font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary)
        .padding(.horizontal, 12).padding(.vertical, 6)
        .background(.bar)
    }
}

struct SessionRow: View {
    @EnvironmentObject var m: AppModel
    let s: SessionItem
    let selected: Bool
    @State private var hover = false

    private var metaColor: Color { selected ? .white.opacity(0.85) : .secondary }
    private var pathColor: Color { selected ? .white.opacity(0.75) : Color(nsColor: .tertiaryLabelColor) }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                AgentBadge(agent: s.source, onAccent: selected)
                Text("\(s.message_count) 轮").font(.system(size: 10, design: .monospaced)).foregroundStyle(metaColor)
                if !writableAgents.contains(s.source) {
                    MiniBadge(text: "只读源", color: agentPalette(s.source).text, onAccent: selected)
                }
                if s.native_archived == true && !s.archived {
                    MiniBadge(text: "原端归档", onAccent: selected).help("在原 Agent 中已归档(与本工具的归档无关)")
                }
                if s.archived { MiniBadge(text: "已归档", color: .purple, onAccent: selected) }
                Spacer()
                if let d = s.updated {
                    Text(Fmt.short(d)).font(.system(size: 11, design: .monospaced)).foregroundStyle(metaColor)
                }
            }
            Text(s.title.isEmpty ? "(无标题会话)" : s.title)
                .font(.system(size: 12, weight: s.title.isEmpty ? .regular : .semibold))
                .italic(s.title.isEmpty)
                .foregroundStyle(selected ? .white : (s.title.isEmpty ? .secondary : .primary))
                .lineLimit(2)
            if !s.cwd.isEmpty {
                HStack {
                    Text(displayPath(s.cwd)).font(.system(size: 10, design: .monospaced))
                        .foregroundStyle(pathColor).lineLimit(1).truncationMode(.head)
                    Spacer()
                    if hover || s.archived {
                        Button { Task { await m.toggleArchive(s) } } label: {
                            Image(systemName: s.archived ? "tray.and.arrow.up" : "archivebox")
                                .font(.system(size: 11))
                        }
                        .buttonStyle(.borderless)
                        .foregroundStyle(selected ? .white : .purple)
                        .help(s.archived ? "取消归档" : "归档该会话")
                    }
                }
            }
        }
        .padding(.vertical, 3)
        .onHover { hover = $0 }
    }
}
