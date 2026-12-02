import SwiftUI
import AppKit

// Design tokens from stitch_agent_sync_macos_design_system/DESIGN.md (macOS Native Light).
// Light values follow the spec exactly; dark values are adaptive approximations so the
// app keeps supporting the system appearance.

extension NSColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255,
                  green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255,
                  alpha: alpha)
    }
}

/// A color that switches between two hex values with the system appearance.
func adaptiveColor(_ light: UInt32, _ dark: UInt32, alpha: CGFloat = 1) -> Color {
    Color(nsColor: NSColor(name: nil) { appearance in
        let dark_ = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        return NSColor(hex: dark_ ? dark : light, alpha: alpha)
    })
}

/// Per-agent palette: dot (identity), text (badge foreground), tint (badge background), border.
struct AgentPalette {
    let dot: Color
    let text: Color
    let tint: Color
    let border: Color
}

func agentPalette(_ a: String) -> AgentPalette {
    switch a {
    case "opencode":
        return AgentPalette(dot: adaptiveColor(0x10B981, 0x34D399),
                            text: adaptiveColor(0x059669, 0x6EE7B7),
                            tint: adaptiveColor(0xECFDF5, 0x0C2E25),
                            border: adaptiveColor(0xA7F3D0, 0x166534))
    case "dsh":
        return AgentPalette(dot: adaptiveColor(0x2563EB, 0x60A5FA),
                            text: adaptiveColor(0x1D4ED8, 0x93C5FD),
                            tint: adaptiveColor(0xEFF6FF, 0x12233F),
                            border: adaptiveColor(0xBFDBFE, 0x1E3A8A))
    case "workbuddy":
        return AgentPalette(dot: adaptiveColor(0xF59E0B, 0xFBBF24),
                            text: adaptiveColor(0xB45309, 0xFCD34D),
                            tint: adaptiveColor(0xFFFBEB, 0x2E2208),
                            border: adaptiveColor(0xFDE68A, 0x78510F))
    case "antigravity":
        return AgentPalette(dot: adaptiveColor(0x8B5CF6, 0xA78BFA),
                            text: adaptiveColor(0x6D28D9, 0xC4B5FD),
                            tint: adaptiveColor(0xF5F3FF, 0x231A3D),
                            border: adaptiveColor(0xDDD6FE, 0x5B21B6))
    default:
        return AgentPalette(dot: .gray, text: .secondary, tint: .gray.opacity(0.12), border: .gray.opacity(0.3))
    }
}

enum MacTheme {
    /// Primary action blue from the spec (#0066CC light, system blue dark).
    static let accent = adaptiveColor(0x0066CC, 0x0A84FF)
    static let hairline = Color(nsColor: .separatorColor)
    static let cardBorder = Color.primary.opacity(0.09)
    /// Assistant message card.
    static let card = Color(nsColor: .controlBackgroundColor)
    /// Message stream canvas.
    static let canvas = adaptiveColor(0xFBFBFC, 0x1E1E20)
    /// Code blocks stay dark in both appearances.
    static let codeBg = Color(nsColor: NSColor(hex: 0x1E222B))
    static let codeHeaderBg = Color(nsColor: NSColor(hex: 0x171A21))
    static let codeText = Color(nsColor: NSColor(hex: 0x6EE7B7))
}

// MARK: - System actions

func copyToPasteboard(_ s: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(s, forType: .string)
}

func revealInFinder(_ path: String) {
    let p = (path as NSString).expandingTildeInPath
    NSWorkspace.shared.selectFile(p, inFileViewerRootedAtPath: (p as NSString).deletingLastPathComponent)
}
