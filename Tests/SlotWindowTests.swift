import AppKit
import SQLite3
import WebKit

// Run from the repository root after ./build.sh --public.
// swiftc -parse-as-library Tests/SlotWindowTests.swift -o .build/SlotWindowTests
// .build/SlotWindowTests .build/public/FilmShelf.app/Contents/Resources
//
// This executable links no application host, camera watcher or USB helper.
// WebKit loads only the current UI sources and the public demo illustrations.
@main final class SlotWindowTests: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    let fm = FileManager.default
    let output = FileManager.default.temporaryDirectory.appendingPathComponent("FilmShelfSlots-" + UUID().uuidString)
    lazy var ui = output.appendingPathComponent("UI")
    var window: NSWindow!
    var web: WKWebView!
    var initial = ""

    static func main() {
        let app = NSApplication.shared
        let test = SlotWindowTests()
        app.delegate = test
        app.setActivationPolicy(.accessory)
        DispatchQueue.main.asyncAfter(deadline: .now() + 40) { test.finish("timeout") }
        withExtendedLifetime(test) { app.run() }
    }

    func finish(_ error: String? = nil) -> Never {
        try? fm.removeItem(at: ui)
        if let error = error {
            fputs("FAIL \(error)\n", stderr)
            exit(1)
        }
        print("PASS isolated slot tests. Screenshots", output.path)
        exit(0)
    }

    func prepare() throws {
        guard CommandLine.arguments.count == 2 else { finish("Pass the public app's Resources folder") }
        let resources = URL(fileURLWithPath: CommandLine.arguments[1])
        var database: OpaquePointer?
        defer { sqlite3_close(database) }
        guard sqlite3_open_v2(resources.appendingPathComponent("recipes.sqlite").path,
                              &database, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { finish("Missing demo catalog") }
        var query: OpaquePointer?
        defer { sqlite3_finalize(query) }
        guard sqlite3_prepare_v2(database, "SELECT json FROM recipes ORDER BY rowid", -1, &query, nil) == SQLITE_OK
            else { finish("Missing recipes table") }
        var rows = [[String:Any]]()
        while sqlite3_step(query) == SQLITE_ROW {
            let data = Data(bytes: sqlite3_column_text(query, 0), count: Int(sqlite3_column_bytes(query, 0)))
            guard let row = try JSONSerialization.jsonObject(with: data) as? [String:Any],
                  row["original"] as? Bool == true else { finish("Use the original public demo recipes only") }
            rows.append(row)
        }
        let profiles = try Data(contentsOf: resources.appendingPathComponent("camera/profiles.json"))
        let input: [String:Any] = ["rows":rows, "cameras":["Early IV":["X-T3"]], "lang":"zh",
                                   "usbProfiles":try JSONSerialization.jsonObject(with: profiles)]
        initial = String(decoding: try JSONSerialization.data(withJSONObject: input), as: UTF8.self)
        try fm.createDirectory(at: ui, withIntermediateDirectories: true)
        let source = URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent("App")
        for file in try fm.contentsOfDirectory(at: source, includingPropertiesForKeys: nil)
        where ["html", "js", "css"].contains(file.pathExtension) {
            try fm.copyItem(at: file, to: ui.appendingPathComponent(file.lastPathComponent))
        }
        try fm.copyItem(at: resources.appendingPathComponent("UI/photos"), to: ui.appendingPathComponent("photos"))
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do { try prepare() } catch { finish(error.localizedDescription) }
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let bridge = """
        window.requests = []
        window.webkit = {messageHandlers:{shelf:{postMessage: msg => requests.push(msg)}}}
        """
        config.userContentController.addUserScript(WKUserScript(source: bridge, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let frame = NSRect(x: 0, y: 0, width: 1220, height: 880)
        web = WKWebView(frame: frame, configuration: config)
        web.navigationDelegate = self
        window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.title = "FilmShelf · 模拟 X-T3 · 离线档位测试"
        window.contentView = web
        window.orderFrontRegardless()
        web.loadFileURL(ui.appendingPathComponent("index.html"), allowingReadAccessTo: ui)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        check("independent C1, C2 and C3 selections", """
        startShelf(\(initial))
        const connection = {model:'X-T3', firmware:'5.11', status:'connected'}
        cameraChanged({...connection})
        $('[data-action=camera]').click()
        const [a,b] = state.rows.filter(Bodies.eligible)
        const slot = i => $('[data-action=slot][data-value="C'+i+'"]')
        const label = i => slot(i).innerText
        const choose = id => {
            const input = $('#choose')
            input.value = id
            input.dispatchEvent(new Event('change',{bubbles:true}))
        }
        const expect = (ok, why) => {if (!ok) throw Error(why)}
        const request = action => {
            const message = requests.shift()
            expect(message?.action===action && !requests.length, 'Unexpected request '+JSON.stringify(message))
            return message
        }
        const slots = Array.from({length:7}, (_,i) => ({slot:'C'+(i+1), name:'',
            filmSimulation:'Velvia', whiteBalance:'Auto', wbRed:'0', wbBlue:'0'}))
        const snapshot = {ok:true,model:'X-T3',firmware:'5.11',writable:true,slots}
        window.qa = {connection, a, b, slot, label, choose, expect, request, snapshot}
        expect(a && b && document.querySelectorAll('[data-action=slot]').length===7, 'Missing public examples or slots')
        choose(a.id)
        slot(2).click()
        expect(!$('#choose').value && !$('#preview'), 'C2 inherited C1')
        choose(b.id)
        $('#shared').click()
        slot(3).click()
        expect(!$('#choose').value && !$('#preview'), 'C3 inherited C2')
        choose(a.id)
        slot(2).click()
        expect($('#choose').value===b.id && !$('#shared').checked, 'C2 lost its recipe or shared-shift preference')
        slot(3).click()
        expect($('#choose').value===a.id, 'C3 lost its recipe')
        choose('')
        slot(1).click()
        expect($('#choose').value===a.id && $('#shared').checked, 'Clearing C3 changed C1')
        expect(label(1).includes(a.name) && label(2).includes(b.name) && !label(3).includes(a.name), 'Wrong slot labels')
        expect(label(1).includes('待写入') && label(2).includes('待写入') && !label(3).includes('待写入'), 'Wrong draft indicators')
        expect(!requests.length, 'Choosing a recipe must not send a USB request')
        """, screenshot: "drafts") { [self] in preview() }
    }

    func preview() {
        check("preview, cancel and verify C1 without touching C2", """
        const {a,b,slot,label,expect,request,snapshot} = qa
        const preview = () => {
            $('#preview').click()
            const msg = request('preview')
            expect(msg.slot==='C1' && msg.id===a.id && msg.shared, 'Preview used a different draft')
            usbResult({...snapshot,token:'virtual-C1',warnings:[],warningsEN:[],
                changes:[{field:'name',before:'',after:a.name}]})
            expect($('.review').innerText.includes('C1') && $('.review').innerText.includes(a.name), 'Wrong preview title')
            expect(!label(1).includes('已核对') && !requests.length, 'Preview must not mark C1 written')
        }
        preview()
        $('[data-action=dismiss]').click()
        expect(!requests.length && label(1).includes('待写入'), 'Dismissed preview changed C1')
        preview()
        $('[data-action=commit]').click()
        expect(request('commit').token==='virtual-C1' && !label(1).includes('已核对'), 'Premature success or wrong token')
        const slots = snapshot.slots.map(s => s.slot==='C1' ? {...s,...a.settings,name:a.name} : s)
        usbResult({...snapshot,slots,verified:true,readback:'virtual-readback',warnings:[],warningsEN:[]})
        expect(label(1).includes(a.name) && label(1).includes('已核对') && !label(1).includes('待写入'), 'C1 verification missing')
        expect(label(2).includes(b.name) && label(2).includes('待写入'), 'C2 draft was changed by C1 commit')
        expect(state.success.includes('C1') && state.success.includes(a.name) &&
               document.body.innerText.includes(state.success), 'Missing visible success message for C1 and its recipe')
        """, screenshot: "verified") { [self] in reconnect() }
    }

    func reconnect() {
        check("same-model reconnect clears verified and pending labels", """
        const {a,b,slot,label,expect,connection} = qa
        slot(2).click()
        expect($('#choose').value===b.id && label(1).includes('已核对'), 'Lost C1 verification while editing C2')
        cameraChanged({status:'offline',model:''})
        expect(!slot(1), 'Disconnected camera still shows banks')
        cameraChanged({...connection})
        for (let i=1;i<=7;i++) {
            slot(i).click()
            expect(!$('#choose').value && !label(i).includes(a.name) && !label(i).includes(b.name) &&
                   !label(i).includes('已核对') && !label(i).includes('待写入'), 'Stale connection data in C'+i)
        }
        expect(!requests.length, 'Reconnect sent an unexpected request')
        """) { [self] in finish() }
    }

    func check(_ title: String, _ script: String, screenshot: String? = nil, then: @escaping () -> Void) {
        web.evaluateJavaScript("(() => {\n" + script + "\n})()") { [self] _, error in
            if let error = error { finish(title + " " + String(describing: error)) }
            print("PASS", title)
            guard let name = screenshot else { then(); return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [self] in
                web.takeSnapshot(with: nil) { [self] image, error in
                    guard let data = image?.tiffRepresentation, let bitmap = NSBitmapImageRep(data: data),
                          let png = bitmap.representation(using: .png, properties: [:])
                    else { finish("Snapshot failed " + String(describing: error)) }
                    do { try png.write(to: output.appendingPathComponent(name + ".png")) }
                    catch { finish(error.localizedDescription) }
                    then()
                }
            }
        }
    }
}
