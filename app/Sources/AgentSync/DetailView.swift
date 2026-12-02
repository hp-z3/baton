import SwiftUI

/// Column 3: session header, message quick-jump bar, message stream, persistent one-click handoff bar.
struct DetailView: View {
    @EnvironmentObject var m: AppModel
    let s: SessionItem

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            ScrollViewReader { proxy in
                if let d = m.detail {
                    quickBar(d, proxy: proxy)
                    Divider()
                }
                messageStream
            }
            Divider()
            handoffBar
        }
    }

    // MARK: - Header

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                Text(s.title.isEmpty ? "(无标题会话)" : s.title)
                    .font(.system(size: 15, weight: .semibold)).lineLimit(1).truncationMode(.tail)
                HStack(spacing: 8) {
                    AgentBadge(agent: s.source)
                    Text("\(s.message_count) 轮对话").font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
                    if let d = s.updated {
                        Text("最后更新: \(Fmt.full.string(from: d))").font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
                    }
                    if s.archived { MiniBadge(text: "本地已归档", color: .purple) }
                    else if s.native_archived == true { MiniBadge(text: "原端已归档") }
                    else { MiniBadge(text: "活跃会话", color: .green) }
                }
                if !s.cwd.isEmpty {
                    HStack(spacing: 6) {
                        Image(systemName: "folder").font(.system(size: 11)).foregroundStyle(MacTheme.accent)
                        Text(displayPath(s.cwd)).font(.system(size: 11, design: .monospaced))
                            .lineLimit(1).truncationMode(.head).textSelection(.enabled)
                        Button {
                            copyToPasteboard(s.cwd)
                            m.showToast("已复制完整路径")
                        } label: {
                            Image(systemName: "doc.on.doc").font(.system(size: 10))
                        }
                        .buttonStyle(.borderless).foregroundStyle(.secondary).help("复制完整路径")
                        Button("在访达中显示") { revealInFinder(s.cwd) }
                            .buttonStyle(.bordered).controlSize(.mini)
                    }
                }
            }
            Spacer()
            HStack(spacing: 8) {
                Button { Task { await m.toggleArchive(s) } } label: {
                    Label(s.archived ? "取消归档" : "归档", systemImage: s.archived ? "tray.and.arrow.up" : "archivebox")
                }
                .keyboardShortcut("e", modifiers: .command)
                .help("归档到本工具的本地库(不改动原 Agent)  ⌘E")
                Button { m.openHandoff() } label: {
                    HStack(spacing: 5) {
                        Image(systemName: "arrow.left.arrow.right")
                        Text("转交")
                        ShortcutBadge(key: "⌘T", onAccent: true)
                    }
                }
                .buttonStyle(.borderedProminent)
                .help("把这个会话转交给另一个 Agent  ⌘T")
            }
        }
        .padding(.horizontal, 20).padding(.vertical, 12)
    }

    // MARK: - Quick jump bar

    private func quickBar(_ d: SessionDetail, proxy: ScrollViewProxy) -> some View {
        HStack(spacing: 12) {
            Text("消息速览:").font(.system(size: 10, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(Array(d.messages.enumerated()), id: \.offset) { i, msg in
                        if msg.role == "user" {
                            Button { withAnimation { proxy.scrollTo("msg-\(i)", anchor: .top) } } label: {
                                Text("#\(i + 1) \(snippet(msg))")
                                    .font(.system(size: 10, design: .monospaced))
                                    .padding(.horizontal, 7).padding(.vertical, 2)
                                    .background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 4))
                                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(MacTheme.cardBorder, lineWidth: 1))
                            }
                            .buttonStyle(.plain).foregroundStyle(.primary)
                        }
                    }
                }
            }
            Spacer()
            Toggle("推理过程", isOn: $m.showReasoning)
            Toggle("工具调用", isOn: $m.showTools)
        }
        .toggleStyle(.checkbox).font(.system(size: 11))
        .padding(.horizontal, 20).padding(.vertical, 6)
        .background(.bar)
    }

    private func snippet(_ msg: SessionDetail.Message) -> String {
        let t = msg.blocks.first { $0.kind == "text" }?.text.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return t.isEmpty ? "…" : String(t.prefix(8))
    }

    // MARK: - Message stream

    private var messageStream: some View {
        ScrollView {
            if let d = m.detail {
                LazyVStack(alignment: .leading, spacing: 20) {
                    ForEach(Array(d.messages.enumerated()), id: \.offset) { i, msg in
                        MessageView(msg: msg, index: i + 1, agent: s.source,
                                    showReasoning: m.showReasoning, showTools: m.showTools)
                            .id("msg-\(i)")
                    }
                }
                .padding(20).textSelection(.enabled)
            } else {
                ProgressView().padding(60).frame(maxWidth: .infinity)
            }
        }
        .background(MacTheme.canvas)
    }

    // MARK: - Persistent handoff bar

    private var handoffBar: some View {
        HStack(spacing: 8) {
            Image(systemName: "info.circle").foregroundStyle(MacTheme.accent)
            Group {
                Text("当前会话来自 ") + Text(agentDisplayName(s.source)).bold() +
                Text(",可转交至: ") + Text(m.targets(for: s).map(agentDisplayName).joined(separator: "、")).bold()
            }
            .font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
            Spacer()
            Button { Task { await m.quickHandoff() } } label: {
                HStack(spacing: 5) {
                    Text("一键转交至 \(agentDisplayName(m.defaultTarget(for: s)))")
                    Image(systemName: "arrow.right").font(.system(size: 10, weight: .semibold))
                }
            }
            .buttonStyle(.borderedProminent)
            .help("以原生模式直接转交,\n失败可改用注入模式")
        }
        .padding(.horizontal, 20).padding(.vertical, 8)
        .background(.bar)
    }
}
