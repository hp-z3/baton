import AppKit
import WebKit

/// Window content: a WKWebView hosting the UI, with window dragging driven by regions the page reports
/// (title bars are web content, so the system cannot know which parts are draggable).
final class AppWebView: WKWebView {
    var dragRects: [NSRect] = []     // in web (top-left origin) coordinates
    var noDragRects: [NSRect] = []

    override var mouseDownCanMoveWindow: Bool { false }

    // Without this the first click on an inactive window only activates it, so opening a session took two clicks.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func mouseDown(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        let pt = NSPoint(x: p.x, y: isFlipped ? p.y : bounds.height - p.y)
        if dragRects.contains(where: { $0.contains(pt) }) && !noDragRects.contains(where: { $0.contains(pt) }) {
            if event.clickCount == 2 { window?.performZoom(nil) } else { window?.performDrag(with: event) }
            return
        }
        super.mouseDown(with: event)
    }
}

final class WindowController: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate, NSWindowDelegate {
    let window: NSWindow
    let web: AppWebView
    private let runner = EngineRunner()
    private let queue = DispatchQueue(label: "baton.engine", qos: .userInitiated, attributes: .concurrent)
    private var onReady: (() -> Void)?

    init(onReady: (() -> Void)? = nil) {
        self.onReady = onReady
        let cfg = WKWebViewConfiguration()
        let uc = WKUserContentController()
        cfg.userContentController = uc
        cfg.setURLSchemeHandler(WebAssets(), forURLScheme: WebAssets.scheme)
        web = AppWebView(frame: .zero, configuration: cfg)
        web.setValue(false, forKey: "drawsBackground") // no white flash before the page paints
        if #available(macOS 13.3, *), ProcessInfo.processInfo.environment["BATON_INSPECT"] == "1" { web.isInspectable = true }

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                          backing: .buffered, defer: false)
        super.init()
        uc.addScriptMessageHandler(self, contentWorld: .page, name: "engine")
        web.navigationDelegate = self
        window.delegate = self
        window.title = "Baton"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = false
        window.minSize = NSSize(width: 1120, height: 700)
        window.backgroundColor = NSColor(srgbRed: 0.965, green: 0.957, blue: 0.937, alpha: 1)
        window.appearance = NSAppearance(named: .aqua) // the paper theme is light-only
        window.contentView = web
        window.setFrameAutosaveName("BatonMain")
        if !window.setFrameUsingName("BatonMain") { window.center() }
        web.load(URLRequest(url: URL(string: "\(WebAssets.scheme)://\(WebAssets.host)/index.html")!))
    }

    // MARK: navigation — the UI never leaves its own origin
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.scheme == WebAssets.scheme && url.host == WebAssets.host { decisionHandler(.allow) }
        else { decisionHandler(.cancel) }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }

    // MARK: JS → native
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame,
              let url = message.frameInfo.request.url, url.scheme == WebAssets.scheme, url.host == WebAssets.host,
              let body = message.body as? [String: Any], let op = body["op"] as? String else {
            replyHandler(nil, "rejected"); return
        }
        switch op {
        case "engine":
            let args = (body["args"] as? [Any])?.compactMap { $0 as? String } ?? []
            queue.async {
                do { let out = try self.runner.run(args); DispatchQueue.main.async { replyHandler(out, nil) } }
                catch { DispatchQueue.main.async { replyHandler(nil, error.localizedDescription) } }
            }
        case "handoff":
            let args = (body["args"] as? [Any])?.compactMap { $0 as? String } ?? []
            let job = body["job"] as? String ?? ""
            guard args.first == "handoff" else { replyHandler(nil, "command not allowed"); return }
            queue.async {
                do {
                    let out = try self.runner.run(args) { ev in self.emit(job: job, event: ev) }
                    DispatchQueue.main.async { replyHandler(out, nil) }
                } catch { DispatchQueue.main.async { replyHandler(nil, error.localizedDescription) } }
            }
        case "copy":
            if let t = body["text"] as? String {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(t, forType: .string)
            }
            replyHandler(nil, nil)
        case "reveal":
            if let p = body["path"] as? String, FileManager.default.fileExists(atPath: p) {
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: p)])
                replyHandler(nil, nil)
            } else { replyHandler(nil, "path does not exist") }
        case "dragRegions":
            func rects(_ key: String) -> [NSRect] {
                (body[key] as? [[Double]] ?? []).compactMap { $0.count == 4 ? NSRect(x: $0[0], y: $0[1], width: $0[2], height: $0[3]) : nil }
            }
            web.dragRects = rects("drag")
            web.noDragRects = rects("nodrag")
            replyHandler(nil, nil)
        case "ready":
            let cb = onReady
            onReady = nil
            cb?()
            replyHandler(nil, nil)
        default:
            replyHandler(nil, "unknown op")
        }
    }

    /// Native → JS progress events for a running handoff.
    private func emit(job: String, event: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: ["job": job, "event": event]),
              let json = String(data: data, encoding: .utf8) else { return }
        DispatchQueue.main.async {
            self.web.evaluateJavaScript("window.__batonEvent && window.__batonEvent(\(json))", completionHandler: nil)
        }
    }

    // MARK: window & menu actions
    func openPalette() { web.evaluateJavaScript("window.Baton && window.Baton.palette()", completionHandler: nil) }
    func refresh() { web.evaluateJavaScript("window.Baton && window.Baton.refresh()", completionHandler: nil) }
    func openSettings() { web.evaluateJavaScript("window.Baton && window.Baton.settings()", completionHandler: nil) }
    func openAbout() { web.evaluateJavaScript("window.Baton && window.Baton.about()", completionHandler: nil) }

    /// PNG of the current web content (used by the self-check / screenshots).
    func snapshot(_ done: @escaping (Data?) -> Void) {
        web.takeSnapshot(with: nil) { image, _ in
            guard let img = image, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) else { done(nil); return }
            done(rep.representation(using: .png, properties: [:]))
        }
    }
}
