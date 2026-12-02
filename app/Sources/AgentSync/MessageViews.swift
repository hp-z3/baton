import SwiftUI

// Message stream pieces: bubbles, collapsible reasoning / tool panels, rich text with code blocks.
// These take plain values instead of @EnvironmentObject so AppModel changes don't re-render every message.

struct Avatar: View {
    let letter: String
    var user = false
    var palette: AgentPalette?

    var body: some View {
        Text(letter)
            .font(.system(size: 10, weight: .bold))
            .foregroundStyle(user ? Color.white : (palette?.text ?? .secondary))
            .frame(width: 20, height: 20)
            .background(user ? MacTheme.accent : (palette?.tint ?? Color.gray.opacity(0.15)), in: Circle())
            .overlay(Circle().stroke(user ? Color.clear : (palette?.border ?? Color.gray.opacity(0.3)), lineWidth: 1))
    }
}

struct MessageView: View {
    let msg: SessionDetail.Message
    let index: Int
    let agent: String
    let showReasoning: Bool
    let showTools: Bool
    var isUser: Bool { msg.role == "user" }

    private var texts: [SessionDetail.Block] { msg.blocks.filter { $0.kind == "text" && !$0.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty } }
    private var reasonings: [SessionDetail.Block] { showReasoning ? msg.blocks.filter { $0.kind == "reasoning" } : [] }
    private var tools: [SessionDetail.Block] { showTools ? msg.blocks.filter { $0.kind == "tool" } : [] }

    var body: some View {
        VStack(alignment: isUser ? .trailing : .leading, spacing: 5) {
            HStack(spacing: 6) {
                if isUser { Spacer() }
                Text("#\(index)").font(.system(size: 10, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
                if let d = msg.time {
                    Text("· \(Fmt.hms.string(from: d))").font(.system(size: 10, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
                }
                Text(isUser ? "User (用户)" : "\(agentDisplayName(agent)) Assistant").font(.system(size: 11, weight: .semibold))
                if !isUser, let mod = msg.model, !mod.isEmpty { MiniBadge(text: mod) }
                Avatar(letter: isUser ? "U" : String(agentDisplayName(agent).prefix(1)), user: isUser, palette: agentPalette(agent))
                if !isUser { Spacer() }
            }
            if isUser {
                HStack {
                    Spacer(minLength: 60)
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(Array(texts.enumerated()), id: \.offset) { _, b in
                            Text(b.text).font(.system(size: 12)).frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                    .padding(.horizontal, 14).padding(.vertical, 10)
                    .background(MacTheme.accent, in: UnevenRoundedRectangle(topLeadingRadius: 14, bottomLeadingRadius: 14, bottomTrailingRadius: 4, topTrailingRadius: 14))
                    .foregroundStyle(.white)
                }
            } else {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 10) {
                        if !reasonings.isEmpty { ReasoningPanel(texts: reasonings.map { $0.text }) }
                        if !tools.isEmpty { ToolsPanel(tools: tools) }
                        ForEach(Array(texts.enumerated()), id: \.offset) { _, b in RichText(text: b.text) }
                    }
                    .padding(14)
                    .background(MacTheme.card, in: UnevenRoundedRectangle(topLeadingRadius: 4, bottomLeadingRadius: 12, bottomTrailingRadius: 12, topTrailingRadius: 12))
                    .overlay(UnevenRoundedRectangle(topLeadingRadius: 4, bottomLeadingRadius: 12, bottomTrailingRadius: 12, topTrailingRadius: 12).stroke(MacTheme.cardBorder, lineWidth: 1))
                    .shadow(color: .black.opacity(0.04), radius: 2, y: 1)
                    Spacer(minLength: 20)
                }
            }
        }
    }
}

/// Collapsible purple thinking panel.
struct ReasoningPanel: View {
    let texts: [String]
    @State private var expanded = true

    var body: some View {
        VStack(spacing: 0) {
            PanelHeader(icon: "brain", tint: .purple, title: "深度推理过程 (Thinking Process)", expanded: $expanded)
            if expanded {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(texts.enumerated()), id: \.offset) { _, t in
                        Text(t).font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                .padding(12)
                .overlay(alignment: .top) { Rectangle().fill(Color.purple.opacity(0.2)).frame(height: 1) }
            }
        }
        .background(Color.purple.opacity(0.05))
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.purple.opacity(0.25), lineWidth: 1))
    }
}

/// Collapsible blue tool-call panel with an outcome summary badge.
struct ToolsPanel: View {
    let tools: [SessionDetail.Block]
    @State private var expanded = true

    private var errors: Int { tools.filter { $0.tool?.status == "error" }.count }
    private var pending: Int { tools.filter { $0.tool?.status == "pending" }.count }

    var body: some View {
        VStack(spacing: 0) {
            PanelHeader(icon: "terminal", tint: MacTheme.accent, title: "工具调用 (\(tools.count) 项操作)", expanded: $expanded) {
                if errors > 0 { MiniBadge(text: "\(errors) 项失败", color: .red) }
                else if pending > 0 { MiniBadge(text: "\(pending) 项进行中") }
                else { MiniBadge(text: "全部执行成功", color: .green) }
            }
            if expanded {
                VStack(spacing: 6) {
                    ForEach(Array(tools.enumerated()), id: \.offset) { _, b in
                        let status = b.tool?.status ?? "completed"
                        HStack(spacing: 7) {
                            Image(systemName: status == "error" ? "xmark.circle.fill" : (status == "pending" ? "clock" : "checkmark.circle.fill"))
                                .foregroundStyle(status == "error" ? Color.red : (status == "pending" ? Color.secondary : Color.green))
                            Text(b.tool?.name ?? "tool").font(.system(size: 11, design: .monospaced))
                            Spacer()
                            Text(status).font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary)
                        }
                        .padding(.horizontal, 8).padding(.vertical, 6)
                        .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 6))
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(MacTheme.cardBorder, lineWidth: 1))
                    }
                }
                .padding(10)
                .overlay(alignment: .top) { Rectangle().fill(MacTheme.accent.opacity(0.2)).frame(height: 1) }
            }
        }
        .background(MacTheme.accent.opacity(0.04))
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(MacTheme.accent.opacity(0.22), lineWidth: 1))
    }
}

/// Shared collapsible panel header with chevron.
struct PanelHeader<Accessory: View>: View {
    let icon: String
    let tint: Color
    let title: String
    @Binding var expanded: Bool
    @ViewBuilder var accessory: Accessory

    init(icon: String, tint: Color, title: String, expanded: Binding<Bool>, @ViewBuilder accessory: () -> Accessory = { EmptyView() }) {
        self.icon = icon; self.tint = tint; self.title = title; self._expanded = expanded; self.accessory = accessory()
    }

    var body: some View {
        Button { withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() } } label: {
            HStack(spacing: 7) {
                Image(systemName: icon).foregroundStyle(tint)
                Text(title).font(.system(size: 11, weight: .semibold))
                accessory
                Spacer()
                Image(systemName: "chevron.down").font(.system(size: 9, weight: .semibold)).foregroundStyle(tint)
                    .rotationEffect(.degrees(expanded ? 180 : 0))
            }
            .padding(.horizontal, 12).padding(.vertical, 8)
            .background(tint.opacity(0.1))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

/// Plain text with fenced ``` code blocks.
struct RichText: View {
    let text: String
    var body: some View {
        let segs = Array(text.components(separatedBy: "```").enumerated())
        VStack(alignment: .leading, spacing: 8) {
            ForEach(segs, id: \.offset) { i, seg in
                if i % 2 == 1 {
                    CodeBlock(raw: seg)
                } else {
                    let t = seg.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !t.isEmpty {
                        Text(t).font(.system(size: 12)).frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
        }
    }
}

/// Dark code block with language header and copy button.
struct CodeBlock: View {
    let raw: String
    @State private var copied = false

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
        VStack(spacing: 0) {
            HStack(spacing: 6) {
                Image(systemName: "chevron.left.forwardslash.chevron.right").font(.system(size: 9)).foregroundStyle(.orange)
                Text(p.lang.isEmpty ? "代码" : p.lang).font(.system(size: 10, design: .monospaced)).foregroundStyle(.white.opacity(0.65))
                Spacer()
                Button {
                    copyToPasteboard(p.code)
                    copied = true
                    Task {
                        try? await Task.sleep(nanoseconds: 1_500_000_000)
                        if !Task.isCancelled { copied = false }
                    }
                } label: {
                    Label(copied ? "已复制" : "复制代码", systemImage: copied ? "checkmark" : "doc.on.doc")
                        .font(.system(size: 10)).foregroundStyle(.white.opacity(0.8))
                }
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 12).padding(.vertical, 7)
            .background(MacTheme.codeHeaderBg)
            ScrollView(.horizontal) {
                Text(p.code).font(.system(size: 11, design: .monospaced)).foregroundStyle(MacTheme.codeText)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
            }
        }
        .background(MacTheme.codeBg)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.primary.opacity(0.15), lineWidth: 1))
    }
}
