import SwiftUI

/// Handoff sheet: target/mode form, then executing / success / failure states.
/// Driven entirely by `m.handoffState`.
struct HandoffSheet: View {
    @EnvironmentObject var m: AppModel
    @Environment(\.dismiss) private var dismiss
    let s: SessionItem

    var body: some View {
        VStack(spacing: 0) {
            sheetHeader
            flowViz
            Divider()
            content
            Divider()
            sheetFooter
        }
        .frame(width: 560)
    }

    // MARK: - Header & flow visualization

    private var sheetHeader: some View {
        HStack(spacing: 10) {
            Image(systemName: "arrow.left.arrow.right")
                .font(.system(size: 13, weight: .semibold)).foregroundStyle(.white)
                .frame(width: 30, height: 30)
                .background(LinearGradient(colors: [MacTheme.accent, .indigo], startPoint: .topLeading, endPoint: .bottomTrailing),
                            in: RoundedRectangle(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 1) {
                Text("转交会话 (Session Handover)").font(.system(size: 13, weight: .bold))
                Text(s.title.isEmpty ? "跨 Agent 会话格式转换与上下文继承" : s.title)
                    .font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer()
            Button { dismiss() } label: {
                Image(systemName: "xmark").font(.system(size: 10, weight: .semibold)).foregroundStyle(.secondary)
                    .frame(width: 22, height: 22)
                    .background(Color.primary.opacity(0.06), in: Circle())
            }
            .buttonStyle(.plain).keyboardShortcut(.cancelAction)
        }
        .padding(.horizontal, 16).padding(.vertical, 12)
        .background(.bar)
    }

    private var flowViz: some View {
        HStack {
            agentBox(s.source, role: "SRC", note: "\(s.message_count) 轮对话")
            Spacer()
            VStack(spacing: 4) {
                Text("[from \(agentDisplayName(s.source))] 前缀")
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(MacTheme.accent)
                    .padding(.horizontal, 8).padding(.vertical, 2)
                    .background(MacTheme.accent.opacity(0.1), in: Capsule())
                    .overlay(Capsule().stroke(MacTheme.accent.opacity(0.25), lineWidth: 1))
                Image(systemName: "arrow.right").foregroundStyle(MacTheme.accent)
            }
            Spacer()
            agentBox(m.target, role: "DST", note: "将自动新建独立会话")
        }
        .padding(.horizontal, 28).padding(.vertical, 12)
        .background(MacTheme.accent.opacity(0.03))
    }

    private func agentBox(_ agent: String, role: String, note: String) -> some View {
        let p = agentPalette(agent)
        return HStack(spacing: 10) {
            VStack(spacing: 2) {
                Circle().fill(p.dot).frame(width: 8, height: 8)
                Text(role).font(.system(size: 8, weight: .bold, design: .monospaced)).foregroundStyle(p.text)
            }
            .frame(width: 38, height: 38)
            .background(p.tint, in: RoundedRectangle(cornerRadius: 9))
            .overlay(RoundedRectangle(cornerRadius: 9).stroke(p.border, lineWidth: 1))
            VStack(alignment: .leading, spacing: 1) {
                Text(agentDisplayName(agent)).font(.system(size: 12, weight: .bold)).foregroundStyle(p.text)
                Text(note).font(.system(size: 9, design: .monospaced)).foregroundStyle(.secondary)
            }
        }
    }

    // MARK: - Content by state

    @ViewBuilder private var content: some View {
        switch m.handoffState {
        case .form: form
        case .executing: executing
        case .done(let r): success(r)
        case .failed(let e): failure(e)
        }
    }

    private var form: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                // Step 1: target agent cards
                VStack(alignment: .leading, spacing: 8) {
                    stepLabel("1. 选择目标 Agent", required: true, note: "仅支持可写目标,Antigravity 只读不可选")
                    HStack(spacing: 8) {
                        ForEach(allAgents, id: \.self) { a in targetCard(a) }
                    }
                }
                // Step 2: mode radio cards
                VStack(alignment: .leading, spacing: 8) {
                    stepLabel("2. 选择转交模式")
                    ForEach(HandoffMode.allCases) { mode in modeCard(mode) }
                }
                // Step 3: working directory
                VStack(alignment: .leading, spacing: 8) {
                    stepLabel("3. 目标工作目录 (可选)", note: "留空则默认继承来源目录")
                    TextField("留空沿用原目录", text: $m.overrideCwd)
                        .textFieldStyle(.roundedBorder).font(.system(size: 12, design: .monospaced))
                }
                // Safety callout
                VStack(alignment: .leading, spacing: 4) {
                    Label("原生安全写入保证", systemImage: "shield.checkered")
                        .font(.system(size: 11, weight: .semibold)).foregroundStyle(.green)
                    Text("• 原会话不会被修改或删除,目标端生成新会话「[from \(agentDisplayName(s.source))] …」")
                    Text("• 目标数据库写入前会自动创建备份;DSH 采用独立文件追加机制。")
                }
                .font(.system(size: 11)).foregroundStyle(.secondary)
                .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.green.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.green.opacity(0.25), lineWidth: 1))
            }
            .padding(18)
        }
        .frame(maxHeight: 480)
    }

    private func stepLabel(_ text: String, required: Bool = false, note: String? = nil) -> some View {
        HStack {
            HStack(spacing: 2) {
                Text(text).font(.system(size: 12, weight: .semibold))
                if required { Text("*").foregroundStyle(.red) }
            }
            if let note { Spacer(); Text(note).font(.system(size: 10)).foregroundStyle(.secondary) }
        }
    }

    private func targetCard(_ a: String) -> some View {
        let p = agentPalette(a)
        let isSource = a == s.source
        let readonly = !writableAgents.contains(a)
        let disabled = isSource || readonly
        let on = m.target == a
        return Button { if !disabled { m.target = a } } label: {
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Circle().fill(p.dot).frame(width: 7, height: 7)
                    Text(agentDisplayName(a)).font(.system(size: 12, weight: .bold))
                        .foregroundStyle(disabled ? .secondary : .primary)
                    Spacer()
                    if on && !disabled { Image(systemName: "checkmark.circle.fill").foregroundStyle(MacTheme.accent) }
                    if isSource { Text("当前来源").font(.system(size: 9, design: .monospaced)).foregroundStyle(.secondary) }
                    if readonly { Text("只读").font(.system(size: 9, design: .monospaced)).foregroundStyle(.secondary) }
                }
                Text(isSource || readonly ? "不可作为转交目标" : targetNote(a))
                    .font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1)
            }
            .padding(10).frame(maxWidth: .infinity, alignment: .leading)
            .background(on && !disabled ? MacTheme.accent.opacity(0.08) : Color(nsColor: .controlBackgroundColor),
                        in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10)
                .stroke(on && !disabled ? MacTheme.accent : MacTheme.cardBorder,
                        style: StrokeStyle(lineWidth: on && !disabled ? 1.5 : 1, dash: disabled ? [4] : [])))
            .opacity(disabled ? 0.55 : 1)
        }
        .buttonStyle(.plain).disabled(disabled)
    }

    private func targetNote(_ a: String) -> String {
        switch a {
        case "dsh": return "仅新建、不覆盖历史"
        case "workbuddy": return "写前自动全量备份 DB"
        case "opencode": return "写前在线备份 SQLite"
        default: return ""
        }
    }

    private func modeCard(_ mode: HandoffMode) -> some View {
        let on = m.mode == mode
        return Button { m.mode = mode } label: {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: on ? "largecircle.fill.circle" : "circle").foregroundStyle(on ? MacTheme.accent : Color.secondary.opacity(0.5))
                    .padding(.top, 1)
                VStack(alignment: .leading, spacing: 3) {
                    HStack {
                        Text(mode.title).font(.system(size: 12, weight: .bold))
                        MiniBadge(text: mode.badge, color: mode == .native ? MacTheme.accent : .orange)
                        Spacer()
                        Text(mode.caption).font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary)
                    }
                    Text(mode.detail).font(.system(size: 11)).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(10)
            .background(on ? MacTheme.accent.opacity(0.06) : Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(on ? MacTheme.accent : MacTheme.cardBorder, lineWidth: on ? 1.5 : 1))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    // MARK: - Executing / success / failure

    private var executing: some View {
        VStack(spacing: 14) {
            ProgressView().controlSize(.large)
            Text("正在安全转交会话...").font(.system(size: 13, weight: .bold))
            Text("正在备份并写入 \(agentDisplayName(m.target)) 的本地存储")
                .font(.system(size: 11, design: .monospaced)).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity).padding(44)
    }

    private func success(_ r: HandoffResult) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Image(systemName: "checkmark").font(.system(size: 13, weight: .bold)).foregroundStyle(.white)
                    .frame(width: 30, height: 30).background(Color.green, in: Circle())
                VStack(alignment: .leading, spacing: 1) {
                    Text("转交成功 (Handover Completed)").font(.system(size: 13, weight: .bold)).foregroundStyle(.green)
                    Text("会话已写入目标 Agent,可立即唤起接着聊。").font(.system(size: 11)).foregroundStyle(.secondary)
                }
            }
            .padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.green.opacity(0.07), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.green.opacity(0.25), lineWidth: 1))

            VStack(spacing: 7) {
                resultRow("实际使用模式", r.mode == "native" ? "原生模式 (Native)" : "注入模式 (Injection)")
                if let n = r.note, !n.isEmpty { resultRow("备注", n) }
                resultRow("目标 Agent", agentDisplayName(m.target))
                if let id = r.id { resultRow("新会话 ID", id, selectable: true) }
                if let b = r.backup, !b.isEmpty { resultRow("数据备份路径", displayPath(b), selectable: true) }
            }
            .padding(12)
            .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(MacTheme.cardBorder, lineWidth: 1))
        }
        .padding(18)
    }

    private func resultRow(_ k: String, _ v: String, selectable: Bool = false) -> some View {
        HStack(alignment: .top) {
            Text(k + ":").foregroundStyle(.secondary).frame(width: 90, alignment: .trailing)
            if selectable { Text(v).foregroundStyle(.primary).textSelection(.enabled).lineLimit(2) }
            else { Text(v).foregroundStyle(MacTheme.accent).lineLimit(2) }
            Spacer()
        }
        .font(.system(size: 11, design: .monospaced))
    }

    private func failure(_ error: String) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 13)).foregroundStyle(.white)
                    .frame(width: 30, height: 30).background(Color.red, in: Circle())
                VStack(alignment: .leading, spacing: 1) {
                    Text(m.mode == .native ? "原生模式写入失败" : "转交失败").font(.system(size: 13, weight: .bold)).foregroundStyle(.red)
                    Text(error).font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(3)
                }
            }
            .padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.red.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.red.opacity(0.25), lineWidth: 1))

            if m.mode == .native {
                VStack(alignment: .leading, spacing: 4) {
                    Label("建议解决方案", systemImage: "lightbulb.fill")
                        .font(.system(size: 11, weight: .semibold)).foregroundStyle(.orange)
                    Text("可以一键改用注入模式 (Injection)。注入模式在目标端新建会话并通过上下文注入历史,无需直接锁定底层数据库。")
                        .font(.system(size: 11)).foregroundStyle(.secondary)
                }
                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.orange.opacity(0.07), in: RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.orange.opacity(0.25), lineWidth: 1))
            }
        }
        .padding(18)
    }

    // MARK: - Footer

    private var sheetFooter: some View {
        HStack {
            Text("快捷键: ⏎ 执行 · Esc 取消").font(.system(size: 10, design: .monospaced)).foregroundStyle(Color(nsColor: .tertiaryLabelColor))
            Spacer()
            switch m.handoffState {
            case .form:
                Button("取消") { dismiss() }
                Button { Task { await m.handoff() } } label: {
                    Label("执行转交", systemImage: "play.fill")
                }
                .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            case .executing:
                Button { } label: {
                    HStack(spacing: 6) { ProgressView().controlSize(.small); Text("转交中…") }
                }
                .buttonStyle(.borderedProminent).disabled(true)
            case .done:
                Button("完成") { dismiss() }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            case .failed:
                Button("取消") { dismiss() }
                if m.mode == .native {
                    Button { Task { await m.retryAsInject() } } label: {
                        Label("改用注入模式重试", systemImage: "arrow.triangle.2.circlepath")
                    }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                } else {
                    Button { m.handoffState = .form } label: { Label("返回修改", systemImage: "chevron.left") }
                        .keyboardShortcut(.defaultAction)
                }
            }
        }
        .padding(.horizontal, 16).padding(.vertical, 12)
        .background(.bar)
    }
}
