import AppKit

/// Coordinates local photos on the main thread. The web view receives names,
/// opaque handles and small display images, never paths or full-size originals.
final class Studio {
    private let catalog: Catalog
    private let prefs: UserDefaults
    private let send: (Object)->Void
    private var selection = PhotoSelection()
    private let work:OperationQueue = {
        let q = OperationQueue()
        q.name = "local.filmshelf.xt3.preview"
        q.maxConcurrentOperationCount = 1
        q.qualityOfService = .userInitiated
        return q
    }()
    // Only touched from the serial preview queue.
    private lazy var developer = Develop()
    private var previews:BlockOperation?
    private var thumbs = [String:BlockOperation]()
    private var batch:BatchExport?
    private var outputs = [URL]()
    var exporting:Bool {batch != nil}
    var chooseDirectory:(()->URL?)?
    private var english:Bool {prefs.string(forKey:"language") == "en"}

    init(catalog:Catalog, prefs:UserDefaults, send:@escaping (Object)->Void){
        self.catalog=catalog
        self.prefs=prefs
        self.send=send
    }

    func receive(_ op:String, _ input:Object) {
        if op == "photoCancel" {batch?.cancel(); return}
        guard !exporting else {return}
        switch op {
        case "photoOpen":
            let panel=NSOpenPanel()
            panel.title=english ? "Open photos" : "打开照片"
            panel.canChooseDirectories=false
            panel.allowsMultipleSelection=true
            panel.allowedFileTypes=PhotoSelection.extensions
            if panel.runModal() == .OK {add(panel.urls)}
        case "photoRemove":
            let ids=input["ids"] as? [String] ?? []
            selection.remove(ids)
            for id in ids {thumbs.removeValue(forKey:id)?.cancel()}
            previews?.cancel()
            let release=BlockOperation { [weak self] in self?.developer.clear() }
            release.queuePriority = .veryHigh
            work.addOperation(release)
        case "photoPreview":
            guard let id=input["id"] as? String, let url=selection.lookup(id),
                  let key=input["recipe"] as? String, let settings=catalog.recipe(key)?["settings"] as? [String:String],
                  let serial=input["serial"] as? Int else {return}
            render(id,url,settings,serial)
        case "photoExport": export(input)
        case "photoReveal":
            if !outputs.isEmpty { NSWorkspace.shared.activateFileViewerSelecting(Array(outputs.prefix(100))) }
        default: break
        }
    }

    func add(_ urls:[URL]){
        let ids=selection.add(urls)
        if ids.isEmpty {NSSound.beep();return}
        let photos=ids.compactMap { id -> Object? in
            guard let url=selection.lookup(id) else {return nil}
            return ["id":id,"name":url.lastPathComponent]
        }
        send(["type":"add","photos":photos])
        for id in ids {
            guard let url=selection.lookup(id), thumbs[id] == nil else {continue}
            let op=BlockOperation { [weak self] in
                guard let self=self else {return}
                let data=autoreleasepool { try? self.developer.thumbnail(url,maxEdge:256) }
                DispatchQueue.main.async {
                    self.thumbs[id]=nil
                    guard self.selection.lookup(id) != nil, let bytes=data else {return}
                    self.send(["type":"thumb","id":id,"src":bytes.base64EncodedString()])
                }
            }
            op.queuePriority = .low
            thumbs[id]=op
            work.addOperation(op)
        }
    }

    private func render(_ id:String,_ url:URL,_ settings:[String:String],_ serial:Int){
        previews?.cancel()
        let op=BlockOperation()
        op.queuePriority = .veryHigh
        op.addExecutionBlock { [weak self, weak op] in
            guard let self=self,let request=op,!request.isCancelled else {return}
            let event:Object=autoreleasepool {
                var message:Object=["type":"preview","id":id,"serial":serial]
                do {
                    let pair=try self.developer.preview(url,settings:settings,maxEdge:2000)
                    message["width"]=pair.width
                    message["height"]=pair.height
                    message["original"]=pair.original.base64EncodedString()
                    message["processed"]=pair.processed.base64EncodedString()
                } catch let e as DevelopError {
                    message["zh"]=e.zh
                    message["en"]=e.en
                } catch {
                    message["zh"]="无法打开照片。请检查文件是否完整，以及 macOS 是否支持该格式。"
                    message["en"]="Could not open the photo. Check that it is intact and supported by macOS."
                }
                return message
            }
            DispatchQueue.main.async {
                if !request.isCancelled, self.selection.lookup(id) != nil {self.send(event)}
            }
        }
        previews=op
        work.addOperation(op)
    }

    private func destination()->URL? {
        if let choose=chooseDirectory {return choose()}
        let panel=NSOpenPanel()
        panel.title=english ? "Export JPEG to folder" : "选择 JPEG 导出文件夹"
        panel.prompt=english ? "Export" : "导出"
        panel.canChooseFiles=false
        panel.canChooseDirectories=true
        panel.canCreateDirectories=true
        return panel.runModal() == .OK ? panel.url : nil
    }

    private func export(_ input:Object){
        func invalid(){ send(["type":"invalid"]) }
        guard let requests=input["items"] as? [[String:String]], !requests.isEmpty,
              let quality=input["quality"] as? Int,(1...100).contains(quality),
              let longEdge=input["edge"] as? Int,let w=input["maxWidth"] as? Int,let h=input["maxHeight"] as? Int,
              [longEdge,w,h].allSatisfy({ (0...65535).contains($0) }) else {invalid();return}
        var items=[BatchItem]()
        for request in requests {
            guard let id=request["id"],let url=selection.lookup(id),let key=request["recipe"],
                  let settings=catalog.recipe(key)?["settings"] as? [String:String] else {invalid();return}
            items.append(BatchItem(source:url,recipeID:key,settings:settings))
        }
        guard let folder=destination() else {send(["type":"dismissFolder"]);return}
        let job=BatchExport()
        batch=job
        let en=english
        let renderer=Develop()
        let box=ExportSize(maxWidth:w,maxHeight:h)
        work.isSuspended=true
        send(["type":"start","total":items.count])
        let started=job.start(items:items,directory:folder,longEdge:longEdge,quality:quality,render:{url,settings,edge,q in
            do {
                var limit=edge
                if w>0 || h>0 {
                    let info=try renderer.info(url)
                    limit=box.edge(width:info.width,height:info.height)
                }
                return try renderer.jpeg(url,settings:settings,maxEdge:limit,quality:q)
            } catch let e as DevelopError {
                throw NSError(domain:"FilmShelf.Develop",code:1,userInfo:[NSLocalizedDescriptionKey:en ? e.en : e.zh])
            }
        },progress:{ [weak self] event in
            self?.send(["type":"progress","total":event.total,"completed":event.completed,"name":event.source.lastPathComponent])
        },completion:{ [weak self] report in
            guard let self=self else {return}
            self.batch=nil
            self.work.isSuspended=false
            self.outputs=report.outputs
            let errors=report.failures.map { ["name":$0.source.lastPathComponent,"error":$0.error ?? ""] }
            self.send(["type":"done","cancelled":report.cancelled,"saved":report.outputs.count,
                       "folder":folder.lastPathComponent,"errors":errors])
        })
        if !started {batch=nil;work.isSuspended=false;invalid()}
    }
}
