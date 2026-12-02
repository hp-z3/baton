import SwiftUI

/// Column 1: library views, multi-select agent filter, frequent directories, status footer.
struct SidebarView: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    librarySection
                    agentsSection
                    if !m.quickPaths.isEmpty { pathsSection }
                }
                .padding(12)
            }
            Divider()
            footer
        }
    }

    // MARK: - 会话库

    private var librarySection: some View {
        VStack(alignment: .leading, spacing: 2) {
            header("会话库", trailing: "全部 \(m.sessions.count)")
            ForEach(LibraryFilter.allCases) { lib in
                let on = m.library == lib
                Button { m.library = lib } label: {
                    HStack(spacing: 7) {
                        Image(systemName: lib.icon).font(.system(size: 11)).foregroundStyle(lib.iconColor).frame(width: 14)
                        Text(lib.rawValue).font(.system(size: 12, weight: on ? .semibold : .regular))
                        Spacer()
                        Text("\(m.count(lib))").font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 8).padding(.vertical, 5)
                    .background(on ? Color.primary.opacity(0.08) : Color.clear, in: RoundedRectangle(cornerRadius: 6))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .foregroundStyle(.primary)
            }
        }
    }

    // MARK: - 来源 Agent (多选)

    private var agentsSection: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                header("来源 Agent (多选)")
                Spacer()
                Button("全选") { m.agentSelection = Set(allAgents) }
                    .buttonStyle(.borderless).font(.system(size: 10))
                    .disabled(m.agentSelection.count == allAgents.count)
            }
            ForEach(allAgents, id: \.self) { a in
                let on = m.agentSelection.contains(a)
                let p = agentPalette(a)
                Button { m.toggleAgent(a) } label: {
                    HStack(spacing: 7) {
                        Image(systemName: on ? "checkmark.square.fill" : "square")
                            .font(.system(size: 13)).foregroundStyle(on ? p.dot : Color.secondary.opacity(0.6))
                        Circle().fill(p.dot).frame(width: 7, height: 7)
                        Text(agentDisplayName(a)).font(.system(size: 12, weight: .medium))
                        if !writableAgents.contains(a) { MiniBadge(text: "只读", color: p.text) }
                        Spacer()
                        Text("\(m.count(agent: a))").font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 8).padding(.vertical, 5)
                    .background(Color.clear, in: RoundedRectangle(cornerRadius: 6))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .foregroundStyle(.primary)
                .opacity(on ? 1 : 0.6)
            }
        }
    }

    // MARK: - 高频工作目录

    private var pathsSection: some View {
        VStack(alignment: .leading, spacing: 2) {
            header("高频工作目录")
            ForEach(m.quickPaths, id: \.self) { p in
                let on = m.pathFilter == p
                Button { m.pathFilter = on ? nil : p } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "folder").font(.system(size: 11))
                            .foregroundStyle(on ? MacTheme.accent : .secondary)
                        Text(displayPath(p)).font(.system(size: 11, design: .monospaced))
                            .lineLimit(1).truncationMode(.head)
                        Spacer()
                        if on { Image(systemName: "xmark.circle.fill").font(.system(size: 10)).foregroundStyle(.secondary) }
                    }
                    .padding(.horizontal, 8).padding(.vertical, 4)
                    .background(on ? MacTheme.accent.opacity(0.1) : Color.clear, in: RoundedRectangle(cornerRadius: 6))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .foregroundStyle(.primary)
                .help(p)
            }
        }
    }

    // MARK: - Footer status

    private var footer: some View {
        HStack(spacing: 6) {
            if m.loading {
                ProgressView().controlSize(.mini)
                Text("读取会话…")
            } else {
                Circle().fill(Color.green).frame(width: 6, height: 6)
                Text("\(m.sessions.count) 个会话已加载")
                if let t = m.lastReload {
                    Spacer()
                    Text("更新于 \(Fmt.hms.string(from: t))")
                }
            }
        }
        .font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary)
        .padding(.horizontal, 12).padding(.vertical, 8)
        .background(.bar)
    }

    private func header(_ title: String, trailing: String? = nil) -> some View {
        HStack {
            Text(title).font(.system(size: 10, weight: .bold)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
            if let trailing { Spacer(); Text(trailing).font(.system(size: 9, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor)) }
        }
        .padding(.horizontal, 8).padding(.bottom, 2)
    }
}
