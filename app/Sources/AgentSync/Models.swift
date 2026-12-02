import SwiftUI

let allAgents = ["opencode", "dsh", "workbuddy", "antigravity"]
/// Agents we can write native sessions into. Antigravity is export-only.
let writableAgents = ["opencode", "dsh", "workbuddy"]

func agentDisplayName(_ a: String) -> String {
    switch a {
    case "opencode": return "opencode"
    case "dsh": return "DSH"
    case "workbuddy": return "WorkBuddy"
    case "antigravity": return "Antigravity"
    default: return a
    }
}

/// System semantic colors only, so the palette follows the OS appearance.
func agentColor(_ a: String) -> Color {
    switch a {
    case "opencode": return .green
    case "dsh": return .blue
    case "workbuddy": return .orange
    case "antigravity": return .purple
    default: return .gray
    }
}

/// Replace the home directory prefix with `~`.
func displayPath(_ p: String) -> String {
    let h = NSHomeDirectory()
    return p.hasPrefix(h) ? "~" + String(p.dropFirst(h.count)) : p
}

enum Fmt {
    private static func make(_ f: String, zh: Bool = false) -> DateFormatter {
        let d = DateFormatter()
        d.dateFormat = f
        if zh { d.locale = Locale(identifier: "zh_CN") }
        return d
    }
    static let hm = make("HH:mm")
    static let hms = make("HH:mm:ss")
    static let md = make("MM-dd")
    static let full = make("yyyy-MM-dd HH:mm")
    static let weekday = make("EEE", zh: true)

    /// Compact list time: today HH:mm, yesterday, weekday within a week, else MM-dd.
    static func short(_ d: Date) -> String {
        let cal = Calendar.current
        if cal.isDateInToday(d) { return hm.string(from: d) }
        if cal.isDateInYesterday(d) { return "昨天" }
        let days = cal.dateComponents([.day], from: cal.startOfDay(for: d), to: cal.startOfDay(for: Date())).day ?? 99
        if days < 7 { return weekday.string(from: d) }
        return md.string(from: d)
    }
}

// MARK: - Engine JSON models

struct SessionItem: Identifiable, Decodable, Hashable {
    let source: String
    let session_id: String
    let title: String
    let cwd: String
    let created_ms: Int64?
    let updated_ms: Int64?
    let native_archived: Bool?
    let message_count: Int
    let archived: Bool
    var id: String { "\(source):\(session_id)" }

    var updated: Date? { updated_ms.map { Date(timeIntervalSince1970: Double($0) / 1000) } }
}

struct HandoffResult: Decodable {
    let ok: Bool
    let mode: String?
    let note: String?
    let id: String?
    let path: String?
    let backup: String?
    let error: String?
}

struct SessionDetail: Decodable {
    struct Meta: Decodable { let source: String; let session_id: String; let title: String; let cwd: String }
    struct ToolCall: Decodable { let name: String; let status: String }
    struct Block: Decodable { let kind: String; let text: String; let tool: ToolCall? }
    struct Message: Decodable {
        let role: String
        let blocks: [Block]
        let time_ms: Int64?
        let model: String?
        var time: Date? { time_ms.map { Date(timeIntervalSince1970: Double($0) / 1000) } }
    }
    let meta: Meta
    let messages: [Message]
}

// MARK: - Agent logos (official app icons, bundled as PNG)

private var iconCache: [String: NSImage] = [:]

func agentIcon(_ a: String) -> NSImage? {
    if let i = iconCache[a] { return i }
    var dirs: [String] = []
    if let r = Bundle.main.resourcePath { dirs.append(r + "/AgentIcons") }
    if let root = ProcessInfo.processInfo.environment["AGENTSYNC_ROOT"] { dirs.append(root + "/app/Resources/AgentIcons") }
    dirs.append(FileManager.default.currentDirectoryPath + "/app/Resources/AgentIcons")
    for d in dirs {
        if let i = NSImage(contentsOfFile: d + "/\(a).png") { iconCache[a] = i; return i }
    }
    return nil
}
