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
    mutating func apply(_ result:Object) {
        if let records=result["rows"] as? [Object], !records.isEmpty { rows=records }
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

final class Host: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    let root: URL
    private let bundled: Catalog
    private(set) var catalog: Catalog
    let libraryFolder: URL
    private var storageError=false
    static func exchange(_ base:Catalog, _ root:URL, _ folder:URL, _ request:Object, _ path:String="") throws -> Object {
        let task=Process(), input=Pipe(), output=Pipe()
        task.executableURL=root.deletingLastPathComponent().appendingPathComponent("MacOS/FilmUSB")
        task.arguments=["-I","-S","-B",root.appendingPathComponent("recipeio/cli.py").path,folder.path,path]
        task.standardInput=input
        task.standardOutput=output
        let data=try JSONSerialization.data(withJSONObject:["base":base.rows,"cameras":base.cameras,"request":request])
        try task.run()
        try input.fileHandleForWriting.write(contentsOf:data)
        try input.fileHandleForWriting.close()
        let result=output.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus==0, let obj=try JSONSerialization.jsonObject(with:result) as? Object
        else { throw ShelfError.catalog }
        return obj
    }

    private func chooseRecipeFile(_ request:Object) {
        let failure:Object=["phase":"error","field":"file"]
        guard !busy && !studio.exporting else { deliver("libraryProgress",failure);return }
        preview=nil // Discard any dismissed USB plan before opening a file.
        let url:URL?
        if request["action"] as? String=="recipeImport" {
            let panel=NSOpenPanel()
            panel.allowedFileTypes=["csv","json"]
            panel.allowsMultipleSelection=false
            url=panel.runModal() == .OK ? panel.url:nil
        } else {
            let panel=NSSavePanel()
            let ext=request["format"] as? String=="csv" ? "csv":"json"
            panel.allowedFileTypes=[ext]
            panel.nameFieldStringValue="FilmShelf."+ext
            url=panel.runModal() == .OK ? panel.url:nil
        }
        guard let file=url else { deliver("libraryProgress",["phase":"cancel"]);return }
        busy=true
        let base=bundled,dir=libraryFolder,resources=root
        DispatchQueue.global(qos:.userInitiated).async { [self] in
            let response=(try? Self.exchange(base,resources,dir,request,file.path)) ?? failure
            DispatchQueue.main.async { [self] in
                busy=false
                var status=response
                if status.removeValue(forKey:"rows") != nil {
                    catalog.apply(response)
                    studio.catalog=catalog
                    storageError=false
                    deliver("libraryUpdated",["rows":catalog.rows,"cameras":catalog.cameras,"storageError":false])
                }
                deliver("libraryProgress",status)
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
        libraryFolder = library ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/FilmShelf/Public")
        bundled = try Catalog(resources.appendingPathComponent("recipes.sqlite"))
        catalog = bundled
        if FileManager.default.fileExists(atPath:libraryFolder.appendingPathComponent("Imported/recipes-v1.json").path) {
            let loaded=try Self.exchange(bundled,root,libraryFolder,["action":"load"])
            catalog.apply(loaded)
            storageError=loaded["storageError"] as? Bool ?? false
        }
        let manifest=try Data(contentsOf:resources.appendingPathComponent("camera/profiles.json"))
        guard let profiles=try JSONSerialization.jsonObject(with:manifest) as? [String:Object],
              profiles.values.allSatisfy({ (1...7).contains($0["count"] as? Int ?? 0) }) else {throw ShelfError.catalog}
        self.usbProfiles=profiles
        self.prefs=prefs
    }
    func createWebView() -> WKWebView {
        let config=WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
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
        let initial:Object=["rows":catalog.rows,"cameras":catalog.cameras,"storageError":storageError,"usbProfiles":usbProfiles,"lang":prefs.string(forKey:"language") ?? "zh",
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
        if op=="recipeImport" || op=="recipeExport" { chooseRecipeFile(input);return }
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
