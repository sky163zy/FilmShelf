import AppKit
import SQLite3
import SwiftUI
import WebKit

typealias Object = [String:Any]
enum ShelfError: Error { case catalog, interpreter, camera }

struct Catalog {
    private(set) var rows: [Object]
    private(set) var cameras = [String:[String]]()
    init(_ url: URL) throws {
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        guard sqlite3_open_v2(url.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { throw ShelfError.catalog }
        var query: OpaquePointer?
        defer { sqlite3_finalize(query) }
        guard sqlite3_prepare_v2(db,"SELECT json FROM recipes ORDER BY rowid",-1,&query,nil) == SQLITE_OK else { throw ShelfError.catalog }
        var result: [Object] = []
        while true {
            let status = sqlite3_step(query)
            if status == SQLITE_DONE { break }
            guard status == SQLITE_ROW, let bytes = sqlite3_column_text(query,0),
                  let row = try JSONSerialization.jsonObject(with:Data(bytes:bytes,count:Int(sqlite3_column_bytes(query,0)))) as? Object
            else { throw ShelfError.catalog }
            result.append(row)
        }
        guard !result.isEmpty else { throw ShelfError.catalog }
        rows = result
        var models: OpaquePointer?
        defer { sqlite3_finalize(models) }
        guard sqlite3_prepare_v2(db,"SELECT family,model FROM cameras ORDER BY rowid",-1,&models,nil) == SQLITE_OK else { throw ShelfError.catalog }
        while true {
            let status = sqlite3_step(models)
            if status == SQLITE_DONE { break }
            guard status == SQLITE_ROW, let family=sqlite3_column_text(models,0),
                  let model=sqlite3_column_text(models,1) else {throw ShelfError.catalog}
            cameras[String(cString:family),default:[]].append(String(cString:model))
        }
        guard !cameras.isEmpty else { throw ShelfError.catalog }
    }
    private(set) var updated = ""
    mutating func mergeDownloads(_ directory:URL) {
        let file=directory.appendingPathComponent("library.json")
        guard let data=try? Data(contentsOf:file),
              let obj=try? JSONSerialization.jsonObject(with:data) as? Object,
              obj["version"] as? Int == 1, let date=obj["updated"] as? String,
              let downloaded=obj["rows"] as? [Object], !downloaded.isEmpty,
              let models=obj["cameras"] as? [String:[String]], !models.isEmpty else {return}
        var byKey=[String:Int]()
        for (i,row) in rows.enumerated() { if let k=row["id"] as? String {byKey[k]=i} }
        var merged=rows
        for var row in downloaded {
            guard let id=row["id"] as? String, !id.hasPrefix("shelf-"),
                  id.range(of:"^[a-z0-9][a-z0-9-]{0,149}$",options:.regularExpression) != nil,
                  let source=row["source"] as? String, source.hasPrefix("https://fujixweekly.com/"),
                  row["models"] is [String], row["settings"] is [String:String],
                  row["name"] is String, row["zh"] is String,
                  row["groups"] is [String], row["notes"] is [String],row["notesZH"] is [String],
                  let photo=row["photoID"] as? String,
                  photo.isEmpty || photo.range(of:"^[a-f0-9]{32}$",options:.regularExpression) != nil else {return}
            row["localPhoto"]=true
            if let index=byKey[id] {
                let base=merged[index]
                guard source == base["source"] as? String else {continue}
                for key in ["zh","enText","zhText","notesZH","notes"] { row[key]=base[key] }
                if row["missingPhoto"] as? Bool == true {
                    row["missingPhoto"]=false
                    row["localPhoto"]=false
                    row["photoID"]=base["photoID"]
                    row["photoURL"]=base["photoURL"]
                }
                merged[index]=row
            } else {
                byKey[id]=merged.count
                merged.append(row)
            }
        }
        for (family,list) in models {
            for name in list where !(cameras[family] ?? []).contains(name) {
                cameras[family,default:[]].append(name)
            }
        }
        rows=merged
        updated=date
    }
    func recipe(_ id: String) -> Object? { rows.first { ($0["id"] as? String) == id } }
}

struct USB {
    let resources: URL
    func execute(_ request: Object) throws -> Object {
        let helper = resources.deletingLastPathComponent().appendingPathComponent("MacOS/FilmUSB")
        guard FileManager.default.isExecutableFile(atPath:helper.path) else {throw ShelfError.interpreter}
        let task = Process(), input = Pipe(), output = Pipe()
        task.executableURL = helper
        task.arguments = ["-I","-S","-B",resources.appendingPathComponent("camera/bridge.py").path]
        task.standardInput = input
        task.standardOutput = output
        task.standardError = FileHandle.nullDevice
        let payload = try JSONSerialization.data(withJSONObject:request)
        try task.run()
        input.fileHandleForWriting.write(payload)
        input.fileHandleForWriting.closeFile()
        let result = output.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus == 0, let json = try JSONSerialization.jsonObject(with:result) as? Object else { throw ShelfError.camera }
        return json
    }
}

// Serve only content-addressed local JPEGs, without granting WebKit access to
// the library manifest, camera backups or the user's other files.
final class LibraryPhotos: NSObject, WKURLSchemeHandler {
    let folder: URL
    init(_ library: URL) { folder=library.appendingPathComponent("photos") }
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url=task.request.url, url.host == "sample",
              url.path.range(of:"^/[a-f0-9]{32}\\.jpg$",options:.regularExpression) != nil else {
            task.didFailWithError(URLError(.badURL));return
        }
        let path=folder.appendingPathComponent(url.lastPathComponent)
        guard let facts=try? path.resourceValues(forKeys:[.isSymbolicLinkKey,.fileSizeKey]),
              facts.isSymbolicLink == false, (facts.fileSize ?? Int.max) <= 16_000_000,
              let bytes=try? Data(contentsOf:path,options:.mappedIfSafe),
              bytes.starts(with:[255,216]) else {task.didFailWithError(URLError(.fileDoesNotExist));return}
        task.didReceive(URLResponse(url:url,mimeType:"image/jpeg",expectedContentLength:bytes.count,textEncodingName:nil))
        task.didReceive(bytes)
        task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}

final class Host: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    let root: URL
    private let bundled: Catalog
    private(set) var catalog: Catalog
    private(set) var updateProcess: Process?
    let libraryFolder: URL
    private var syncStatus: Object = [:]

    func cancelLibraryUpdate() {
        if let proc=updateProcess, proc.isRunning {proc.terminate()}
    }

    private func startLibraryUpdate(_ all:Bool) {
        guard updateProcess == nil else {return}
        let task=Process()
        let pipe=Pipe()
        task.executableURL=root.deletingLastPathComponent().appendingPathComponent("MacOS/FilmUSB")
        task.arguments=["-I","-S","-B",root.appendingPathComponent("syncfx/cli.py").path,
                        libraryFolder.path,all ? "all":"cover"]
        task.standardOutput=pipe
        task.standardInput=FileHandle.nullDevice
        let failure:Object=["phase":"error","zh":"更新未完成，请检查网络和安装目录。","en":"Update interrupted. Check the network and installation."]
        do {try task.run()} catch {deliver("libraryProgress",failure);return}
        updateProcess=task
        syncStatus=["phase":"directory"]
        DispatchQueue.global(qos:.utility).async {
            let stream=pipe.fileHandleForReading
            var buf=Data()
            var terminal:Object?
            while true {
                let chunk=stream.availableData
                if chunk.isEmpty {break}
                buf.append(chunk)
                while let end=buf.firstIndex(of:10) {
                    let line=buf[..<end]
                    buf.removeSubrange(...end)
                    guard let event=try? JSONSerialization.jsonObject(with:line) as? Object,
                          let phase=event["phase"] as? String else {continue}
                    if ["done","error","cancelled"].contains(phase) {terminal=event}
                    else {
                        DispatchQueue.main.async {
                            self.syncStatus=event
                            self.deliver("libraryProgress",event)
                        }
                    }
                }
            }
            task.waitUntilExit()
            let result=terminal ?? failure
            DispatchQueue.main.async {
                self.updateProcess=nil
                self.syncStatus=result
                if result["phase"] as? String == "done" {
                    var fresh=self.bundled
                    fresh.mergeDownloads(self.libraryFolder)
                    guard fresh.updated == result["updated"] as? String else {
                        self.syncStatus=failure
                        self.deliver("libraryProgress",failure)
                        return
                    }
                    self.catalog=fresh
                    self.studio.catalog=fresh
                    self.deliver("libraryProgress",result)
                    self.deliver("libraryUpdated",["rows":fresh.rows,"cameras":fresh.cameras,"updated":fresh.updated])
                } else { self.deliver("libraryProgress",result) }
            }
        }
    }


    let usbProfiles:[String:Object]
    let prefs: UserDefaults
    private var preview: (token:String,target:String,experimental:Bool)?
    private(set) var busy = false
    lazy var studio = Studio(catalog:catalog,prefs:prefs) { [weak self] event in
        self?.deliver("photoEvent",event)
    }
    weak var web: WKWebView?
    var onLoaded: (() -> Void)?
    var onLanguageChange: (() -> Void)?
    private let usbQueue=DispatchQueue(label:"local.filmshelf.usb",qos:.userInitiated)
    lazy var cameraLink:CameraLink = CameraLink(supported:Set(usbProfiles.keys),probe:{ [weak self] reply in
        guard let self=self else {return}
        let version=self.cameraLink.revision
        // Give the interface time to enumerate. No polling while unplugged.
        DispatchQueue.main.asyncAfter(deadline:.now()+0.45) { [weak self] in
            guard let self=self,self.cameraLink.revision==version else {return}
            self.usbQueue.async {
                let result=self.usbRequest(["action":"identify"])
                DispatchQueue.main.async {reply(CameraIdentity(response:result))}
            }
        }
    },publish:{ [weak self] info in
        self?.preview=nil
        self?.deliver("cameraChanged",info.message)
    })
    private var retryWatcher:DispatchWorkItem?
    private lazy var watcher:USBWatcher = {
        let watcher=USBWatcher { [weak self] devices in
            self?.retryWatcher?.cancel()
            self?.cameraLink.update(devices)
        }
        watcher.onFailure={ [weak self] in
            guard let self=self else {return}
            self.cameraLink.update(nil)
            self.retryWatcher?.cancel()
            let item=DispatchWorkItem { [weak self] in self?.monitorCameras() }
            self.retryWatcher=item
            DispatchQueue.main.asyncAfter(deadline:.now()+30,execute:item)
        }
        return watcher
    }()
    func monitorCameras(){watcher.start()}
    private func usbRequest(_ request:Object)->Object {
        do {return try USB(resources:root).execute(request)}
        catch ShelfError.interpreter {
            return ["ok":false,"code":"interpreter","error":"缺少内置 USB 组件，请重新安装完整应用。","errorEN":"USB helper missing. Reinstall the complete app."]
        } catch {
            return ["ok":false,"code":"usb","error":"USB 任务未正常结束。请检查相机设置和连接。","errorEN":"USB task interrupted. Check the camera and its connection."]
        }
    }
    init(resources:URL, prefs:UserDefaults = .standard, library:URL? = nil) throws {
        root=resources
        libraryFolder = library ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/FilmShelf/Library")
        bundled = try Catalog(resources.appendingPathComponent("recipes.sqlite"))
        catalog = bundled
        catalog.mergeDownloads(libraryFolder)
        let manifest=try Data(contentsOf:resources.appendingPathComponent("camera/profiles.json"))
        guard let profiles=try JSONSerialization.jsonObject(with:manifest) as? [String:Object],
              profiles.values.allSatisfy({ (1...7).contains($0["count"] as? Int ?? 0) }) else {throw ShelfError.catalog}
        self.usbProfiles=profiles
        self.prefs=prefs
    }
    func createWebView() -> WKWebView {
        let config=WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.setURLSchemeHandler(LibraryPhotos(libraryFolder),forURLScheme:"filmshelf")
        config.userContentController.add(self,name:"shelf")
        let w=WKWebView(frame:.zero,configuration:config)
        web=w
        w.navigationDelegate=self
        let assets=root.appendingPathComponent("UI")
        w.loadFileURL(assets.appendingPathComponent("index.html"),allowingReadAccessTo:assets)
        return w
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let path=root.appendingPathComponent("UI/index.html").standardizedFileURL
        decisionHandler(action.request.url?.standardizedFileURL == path ? .allow : .cancel)
    }
    func webView(_ webView:WKWebView,didFinish navigation: WKNavigation!) {
        let initial:Object=["rows":catalog.rows,"cameras":catalog.cameras,"updated":catalog.updated,"syncStatus":syncStatus,"usbProfiles":usbProfiles,"lang":prefs.string(forKey:"language") ?? "zh",
                            "body":prefs.string(forKey:"cameraFilter") ?? "all",
                            "favorites":prefs.stringArray(forKey:"favorites") ?? [],
                            "layout":prefs.string(forKey:"layout") ?? "grid",
                            "sort":prefs.string(forKey:"sort") ?? "default"]
        deliver("startShelf",initial,done:onLoaded)
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        preview=nil
        if !busy { webView.reload() }
    }
    private func deliver(_ fn:String, _ data:Object,done:(() -> Void)?=nil) {
        guard let bytes=try? JSONSerialization.data(withJSONObject:data) else { return }
        let s=String(decoding:bytes,as:UTF8.self)
        web?.evaluateJavaScript("window.\(fn)(\(s)); void 0") { _,error in
            if let error = error { NSLog("FilmShelf: %@",error.localizedDescription) }
            done?()
        }
    }
    private func confirm(_ target:String, _ experimental:Bool) -> Bool {
        let zh=prefs.string(forKey:"language") != "en"
        let a=NSAlert()
        a.alertStyle = .warning
        let model=cameraLink.current.model
        let direct=usbProfiles[model]?["kind"] as? String == "direct"
        a.messageText = zh ? "确认写入 \(model)？" : "Write to \(model)?"
        let scope = direct
            ? (zh ? "会先备份支持的配方字段，再写入预览中的档位设置。" : "Supported recipe fields are backed up before writing the changes shown.")
            : (zh ? "会先保留当前备份，再通过 USB 回传整份相机设置。" : "A backup is saved before transferring the complete camera settings.")
        a.informativeText=target+"\n\n"+scope+(zh
            ? "若读取值与机内不符，请取消。请保持电量充足，不要拔线或关机。"
            : " Cancel if the values differ from the camera menus. Keep the camera powered and connected.")
        if experimental {
            a.informativeText += zh ? "\n部分参数的写入仍属实验性，完成后请在机内复核。" : "\nSome settings are experimental. Check them on the camera afterwards."
        }
        a.addButton(withTitle: zh ? "取消" : "Cancel")
        a.addButton(withTitle: zh ? "确认写入" : "Write to Camera")
        return a.runModal() == .alertSecondButtonReturn
    }
    func userContentController(_ userContentController: WKUserContentController, didReceive message:WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let input=message.body as? Object,
              let op=input["action"] as? String else {return}
        if op=="libraryCancel" {cancelLibraryUpdate();return}
        if op=="librarySync" {
            guard !busy && !studio.exporting && preview == nil else {
                deliver("libraryProgress",["phase":"error","zh":"请先完成相机操作或导出。","en":"Finish camera operations or export first."])
                return
            }
            startLibraryUpdate(input["allPhotos"] as? Bool == true)
            return
        }
        guard !busy else {return}
        if op.hasPrefix("photo") {studio.receive(op,input);return}
        guard !studio.exporting else {return}
        if op=="rescan" {monitorCameras();return}
        let key = input["id"] as? String ?? ""
        switch op {
        case "prefs":
            if let model=input["body"] as? String,
               ["USB","all"].contains(model) || catalog.cameras.values.contains(where:{$0.contains(model)}) {
                prefs.set(model,forKey:"cameraFilter")
            }
            if let ids=input["favorites"] as? [String] {prefs.set(ids.filter{catalog.recipe($0) != nil}, forKey:"favorites")}
            let selected=input["lang"] as? String == "en" ? "en":"zh"
            if selected != prefs.string(forKey:"language") {
                prefs.set(selected,forKey:"language")
                onLanguageChange?()
            }
            prefs.set(input["layout"] as? String == "list" ? "list":"grid",forKey:"layout")
            prefs.set(input["sort"] as? String ?? "default",forKey:"sort")
            return
        case "article":
            if let s=catalog.recipe(key)?["source"] as? String, let url=URL(string:s),url.scheme=="https",url.host=="fujixweekly.com" {
                NSWorkspace.shared.open(url)
            }
            return
        case "finder":
            let directory=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/FilmShelf/Backups")
            try? FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            if FileManager.default.fileExists(atPath:directory.path) {NSWorkspace.shared.open(directory)}
            return
        default:break
        }
        let model=cameraLink.current.model
        let direct=usbProfiles[model]?["kind"] as? String == "direct"
        let count=usbProfiles[model]?["count"] as? Int ?? 0
        var req:Object=["action":op,"model":model]
        var target=""
        let connection=cameraLink.revision
        let changed:Object=["ok":false,"code":"changed","error":"USB 连接已变化或机型不支持，请重新核对机身与档位。",
                            "errorEN":"USB connection changed or unsupported camera. Check the camera and slots again."]
        if !cameraLink.canTransfer {
            deliver("usbResult",changed)
            return
        }
        switch op {
        case "backups", "read": break
        case "preview":
            guard var r=catalog.recipe(key), let slot=input["slot"] as? String, count>0,
                  (1...count).map({"C\($0)"}).contains(slot),
                  (r["models"] as? [String])?.contains(model) == true,
                  !(r["groups"] as? [String] ?? []).contains(where:{["Video","IR"].contains($0)}),
                  model != "X-T3" || r["usbXT3"] as? Bool == true else {
                deliver("usbResult",["ok":false,"error":"该配方不能同步到当前机型。","errorEN":"This recipe cannot be transferred to this camera."])
                return
            }
            if let delta=(r["modelSettings"] as? [String:[String:String]])?[model],
               let settings=r["settings"] as? [String:String] {
                r["settings"]=settings.merging(delta){_,new in new}
            }
            req["recipe"]=r
            req["slot"]=slot
            req["includeSharedWB"]=input["shared"] as? Bool == true
            let english = r["name"] as? String ?? key
            let chinese = r["zh"] as? String ?? ""
            target=[slot,english,chinese].joined(separator:"  ·  ")
        case "restorePreview":
            guard let name=input["backup"] as? String else {return}
            target=(prefs.string(forKey:"language")=="en" ? (direct ? "Restore recipe banks" : "Full restore") : (direct ? "恢复配方档位" : "恢复整份设置"))+"\n"+name
            req["backup"]=name
        case "commit":
            guard let plan=preview, plan.token == input["token"] as? String, !plan.token.isEmpty,
                  confirm(plan.target,plan.experimental) else {
                deliver("usbResult",["ok":false,"code":"cancel"])
                return
            }
            req["confirm"]=true
            req["token"]=plan.token
            req["allowUnverified"]=plan.experimental
        default:return
        }
        // NSAlert runs a nested event loop. A disconnect may have revoked
        // this preview while the user was reading the confirmation.
        guard (cameraLink.canTransfer && connection==cameraLink.revision) else {
            deliver("usbResult",changed)
            return
        }
        preview=nil
        busy=true
        let activity=ProcessInfo.processInfo.beginActivity(options:[.userInitiated,.idleSystemSleepDisabled],reason:"FilmShelf USB")
        usbQueue.async { [self] in
            let result=usbRequest(req)
            DispatchQueue.main.async { [self] in
                busy=false
                ProcessInfo.processInfo.endActivity(activity)
                guard connection==cameraLink.revision else {
                    deliver("usbResult",changed)
                    return
                }
                if let token=result["token"] as? String, !token.isEmpty {
                    preview=(token,target,!(result["unverified"] as? [String] ?? []).isEmpty)
                }
                deliver("usbResult",result)
            }
        }
    }
}

struct ShelfView: NSViewRepresentable {
    let host: Host
    func makeNSView(context:Context) -> WKWebView { host.createWebView() }
    func updateNSView(_ nsView:WKWebView,context:Context) {}
}
