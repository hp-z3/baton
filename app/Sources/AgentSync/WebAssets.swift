import Foundation
import WebKit

/// Serves the bundled UI (Contents/Resources/Web) under agentsync://app/…, so the page gets a stable
/// origin (localStorage works) and never touches file:// URLs.
final class WebAssets: NSObject, WKURLSchemeHandler {
    static let scheme = "agentsync"
    static let host = "app"

    /// Where the UI files live: the bundle, or AGENTSYNC_WEB for development.
    static func webRoot() -> String {
        let fm = FileManager.default
        if let w = ProcessInfo.processInfo.environment["AGENTSYNC_WEB"], fm.fileExists(atPath: w + "/index.html") { return w }
        if let r = Bundle.main.resourcePath, fm.fileExists(atPath: r + "/Web/index.html") { return r + "/Web" }
        return fm.currentDirectoryPath + "/app/Web"
    }

    private let root: String
    override init() {
        root = (WebAssets.webRoot() as NSString).standardizingPath
        super.init()
    }

    private static let types: [String: String] = [
        "html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8",
        "png": "image/png", "svg": "image/svg+xml", "json": "application/json; charset=utf-8", "ico": "image/x-icon",
    ]

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, url.scheme == WebAssets.scheme, url.host == WebAssets.host else {
            task.didFailWithError(URLError(.badURL)); return
        }
        var rel = url.path.removingPercentEncoding ?? url.path
        if rel.isEmpty || rel == "/" { rel = "/index.html" }
        // Resolve symlinks and ".." first, then require the result to stay inside the web root.
        let full = URL(fileURLWithPath: root + rel).standardizedFileURL.resolvingSymlinksInPath().path
        let rootReal = URL(fileURLWithPath: root).resolvingSymlinksInPath().path
        guard full.hasPrefix(rootReal + "/"), let data = FileManager.default.contents(atPath: full) else {
            let resp = HTTPURLResponse(url: url, statusCode: 404, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "text/plain"])!
            task.didReceive(resp); task.didReceive(Data("not found".utf8)); task.didFinish(); return
        }
        let type = WebAssets.types[(full as NSString).pathExtension.lowercased()] ?? "application/octet-stream"
        let resp = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
                                   headerFields: ["Content-Type": type, "Content-Length": String(data.count), "Cache-Control": "no-store"])!
        task.didReceive(resp)
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
