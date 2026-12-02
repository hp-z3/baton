import SwiftUI
import AppKit

/// Root: 3-column NavigationSplitView (sidebar | session list | detail) + toolbar, sheet, alert, toast.
struct ContentView: View {
    @EnvironmentObject var m: AppModel

    var body: some View {
        NavigationSplitView {
            SidebarView().navigationSplitViewColumnWidth(min: 200, ideal: 230, max: 280)
        } content: {
            SessionListView().navigationSplitViewColumnWidth(min: 300, ideal: 360, max: 480)
        } detail: {
            if let s = m.selection { DetailView(s: s) }
            else { EmptyState(icon: "bubble.left.and.bubble.right", text: "选择一个会话") }
        }
        .tint(MacTheme.accent)
        .searchable(text: $m.search, placement: .toolbar, prompt: "搜索会话标题、路径、关键词")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { Task { await m.reload() } } label: { Label("同步", systemImage: "arrow.clockwise") }
                    .help("刷新会话列表  ⌘R")
            }
            ToolbarItem(placement: .primaryAction) {
                Button { m.openHandoff() } label: {
                    HStack(spacing: 5) {
                        Image(systemName: "arrow.left.arrow.right")
                        Text("转交会话")
                        ShortcutBadge(key: "⌘T", onAccent: true)
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(m.selection == nil)
                .help("把选中的会话转交给另一个 Agent  ⌘T")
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
        .overlay(alignment: .bottomTrailing) {
            if let t = m.toast {
                Label(t, systemImage: "checkmark.circle.fill")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(.primary)
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(MacTheme.cardBorder, lineWidth: 1))
                    .shadow(color: .black.opacity(0.12), radius: 8, y: 3)
                    .padding(20)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.easeInOut(duration: 0.2), value: m.toast)
    }
}
