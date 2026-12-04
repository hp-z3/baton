import AppKit

// Entry point. BATON_SNAPSHOT=<dir> turns the app into a self-check: it loads the UI, waits until the
// page reports it is ready, writes <dir>/native-home.png (a snapshot of the real WKWebView) and exits.

final class AppDelegate: NSObject, NSApplicationDelegate {
    var wc: WindowController?

    func applicationDidFinishLaunching(_ note: Notification) {
        buildMenu()
        let snapDir = ProcessInfo.processInfo.environment["BATON_SNAPSHOT"]
        wc = WindowController(onReady: snapDir == nil ? nil : { [weak self] in self?.selfCheck(into: snapDir!) })
        wc?.window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        if snapDir != nil {
            DispatchQueue.main.asyncAfter(deadline: .now() + 90) { [weak self] in // never hang forever
                let js = "JSON.stringify({status: window.Baton && window.Baton.state.status, errors: window.Baton && window.Baton.state.errors, n: window.Baton && window.Baton.state.sessions.length, href: location.href})"
                self?.wc?.web.evaluateJavaScript(js) { v, e in
                    FileHandle.standardError.write(Data("self-check timed out waiting for the page; page state: \(v as? String ?? "unavailable (\(e?.localizedDescription ?? "no page"))")\n".utf8))
                    exit(2)
                }
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    private func selfCheck(into dir: String) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            self.wc?.snapshot { png in
                try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
                guard let png = png, (try? png.write(to: URL(fileURLWithPath: dir + "/native-home.png"))) != nil else {
                    FileHandle.standardError.write(Data("snapshot failed\n".utf8)); exit(1)
                }
                print("snapshot: \(dir)/native-home.png (\(png.count) bytes)")
                if ProcessInfo.processInfo.environment["BATON_PROBE"] == "1" { self.probe() } else { exit(0) }
            }
        }
    }

    /// Exercises the native bridge from inside the real WKWebView: a real DSH→WorkBuddy handoff with progress
    /// events, then the clipboard. The caller deletes the session it created (the id is printed).
    private func probe() {
        guard let wc = wc else { exit(1) }
        let js = """
        const S = window.Baton.state, B = window.BATON_BRIDGE, out = { native: B.native, sessions: S.sessions.length };
        const src = S.sessions.find(s => s.source === 'dsh' && s.message_count >= 2 && s.message_count <= 6 && !s.title.startsWith('[from'));
        const events = [];
        const r = await B.handoff(['handoff', src.source, src.session_id, 'workbuddy', '--mode', 'native', '--events'], ev => events.push(ev.step + ':' + ev.status));
        out.handoff = { ok: r.ok, id: r.id, mode: r.mode, verify: r.verify && r.verify.ok, events };
        await B.copy('baton-probe');
        let denied = null;
        try { await B.engine(['rm', '-rf', '/']); } catch (e) { denied = String(e.message || e); }
        out.denied = denied;
        return JSON.stringify(out);
        """
        wc.web.callAsyncJavaScript(js, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let v):
                print("probe: \(v as? String ?? "nil")")
                print("dragRects: \(wc.web.dragRects.count) noDragRects: \(wc.web.noDragRects.count)")
                exit(0)
            case .failure(let e):
                FileHandle.standardError.write(Data("probe failed: \(e)\n".utf8)); exit(1)
            }
        }
    }

    @objc func openPalette() { wc?.openPalette() }
    @objc func refresh() { wc?.refresh() }
    @objc func openSettings() { wc?.openSettings() }
    @objc func openAbout() { wc?.openAbout() }

    private func buildMenu() {
        let main = NSMenu()
        func item(_ title: String, _ action: Selector?, _ key: String = "", _ mods: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            i.target = target
            return i
        }
        func submenu(_ title: String, _ items: [NSMenuItem]) {
            let host = NSMenuItem(); main.addItem(host)
            let m = NSMenu(title: title); items.forEach { m.addItem($0) }
            host.submenu = m
        }
        submenu("Baton", [
            item("关于 Baton", #selector(openAbout), target: self),
            .separator(),
            item("设置…  ⌘,", #selector(openSettings), target: self),
            .separator(),
            item("隐藏 Baton", #selector(NSApplication.hide(_:)), "h"),
            item("隐藏其他", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            .separator(),
            item("退出 Baton", #selector(NSApplication.terminate(_:)), "q"),
        ])
        // The web page owns ⌘K / ⌘F / ⌘R / ⌘E / ⌘T, so the menu only lists them (empty key equivalents) to stay discoverable.
        submenu("编辑", [
            item("剪切", #selector(NSText.cut(_:)), "x"), item("拷贝", #selector(NSText.copy(_:)), "c"),
            item("粘贴", #selector(NSText.paste(_:)), "v"), item("全选", #selector(NSText.selectAll(_:)), "a"),
        ])
        submenu("视图", [
            item("命令面板  ⌘K", #selector(openPalette), target: self),
            item("重新扫描  ⌘R", #selector(refresh), target: self),
        ])
        submenu("窗口", [
            item("最小化", #selector(NSWindow.performMiniaturize(_:)), "m"),
            item("缩放", #selector(NSWindow.performZoom(_:))),
        ])
        NSApp.mainMenu = main
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
