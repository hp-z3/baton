import SwiftUI

// Small shared views built on the Theme tokens.

/// Agent identity pill: colored dot + name on a tinted, bordered background.
/// `onAccent` flips it to a legible white-on-accent variant for selected list rows.
struct AgentBadge: View {
    let agent: String
    var onAccent = false

    var body: some View {
        let p = agentPalette(agent)
        HStack(spacing: 4) {
            Circle().fill(onAccent ? Color.white.opacity(0.95) : p.dot).frame(width: 6, height: 6)
            Text(agentDisplayName(agent))
        }
        .font(.system(size: 10, weight: .semibold))
        .foregroundStyle(onAccent ? Color.white : p.text)
        .padding(.horizontal, 6).padding(.vertical, 2)
        .background(onAccent ? Color.white.opacity(0.22) : p.tint, in: RoundedRectangle(cornerRadius: 4))
        .overlay(RoundedRectangle(cornerRadius: 4).stroke(onAccent ? Color.white.opacity(0.35) : p.border, lineWidth: 1))
    }
}

/// Small gray metadata badge, e.g. 原端归档 / 只读源 / 活跃会话.
struct MiniBadge: View {
    let text: String
    var color: Color = .secondary
    var onAccent = false

    var body: some View {
        Text(text)
            .font(.system(size: 9, design: .monospaced))
            .foregroundStyle(onAccent ? Color.white.opacity(0.9) : color)
            .padding(.horizontal, 4).padding(.vertical, 1)
            .background(onAccent ? Color.white.opacity(0.18) : color.opacity(0.1), in: RoundedRectangle(cornerRadius: 3))
            .overlay(RoundedRectangle(cornerRadius: 3).stroke(onAccent ? Color.white.opacity(0.3) : color.opacity(0.25), lineWidth: 1))
    }
}

/// Keyboard shortcut chip rendered inside buttons (⌘T etc.).
struct ShortcutBadge: View {
    let key: String
    var onAccent = false

    var body: some View {
        Text(key)
            .font(.system(size: 9, weight: .medium, design: .monospaced))
            .foregroundStyle(onAccent ? Color.white.opacity(0.95) : Color.secondary)
            .padding(.horizontal, 4).padding(.vertical, 1)
            .background(onAccent ? Color.white.opacity(0.25) : Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 3))
            .overlay(RoundedRectangle(cornerRadius: 3).stroke(onAccent ? Color.clear : Color.primary.opacity(0.15), lineWidth: 1))
    }
}

struct EmptyState: View {
    let icon: String
    let text: String
    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: icon).font(.largeTitle).foregroundStyle(.tertiary)
            Text(text).font(.callout).foregroundStyle(.secondary)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
