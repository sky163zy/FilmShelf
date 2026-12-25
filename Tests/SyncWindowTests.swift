import AppKit
import WebKit

// Offline integration test. Run from the source root with one argument: the
// Resources folder of the public demo .app. Only a disposable test helper is
// installed in our temporary MacOS folder. No CameraLink watcher is started.
@main final class SyncWindowTests: NSObject, NSApplicationDelegate {
    struct Step {
        let title: String
        let action: String
        let expected: String
        let snapshot: String
        init(_ title:String, _ action:String, _ expected:String, _ snapshot:String="") {
            self.title=title
            self.action=action
            self.expected=expected
            self.snapshot=snapshot
        }
    }

    let fm=FileManager.default
    let suite="FilmShelfSyncTests."+UUID().uuidString
    let output=FileManager.default.temporaryDirectory.appendingPathComponent("FilmShelfSyncQA-"+UUID().uuidString)
    lazy var stage=output.appendingPathComponent("Fixture")
    lazy var resources=stage.appendingPathComponent("Resources")
    lazy var library=stage.appendingPathComponent("Library")
    let cover=String(repeating:"a",count:32)
    let sample=String(repeating:"b",count:32)
    var baseCount=0
    var host:Host!
    var window:NSWindow!
    var steps=[Step]()
    var current=0
    var web:WKWebView {host.web!}

    static func main(){
        let app=NSApplication.shared
        let test=SyncWindowTests()
        app.delegate=test
        app.setActivationPolicy(.accessory)
        DispatchQueue.main.asyncAfter(deadline:.now()+60){test.finish("timeout")}
        withExtendedLifetime(test){app.run()}
    }

    func finish(_ error:String?=nil)->Never {
        host?.cancelLibraryUpdate()
        host?.prefs.removePersistentDomain(forName:suite)
        if let error=error {
            fputs("FAIL step \(current) · \(error)\n",stderr)
            exit(1)
        }
        try? fm.removeItem(at:stage)
        print("PASS isolated native library update, offline reload, gallery and cancellation")
        print("Screenshots",output.path)
        exit(0)
    }

    func article(_ id:String, _ title:String, _ zh:String, photo:String, samples:[String]=[]) -> Object {
        let settings=["filmSimulation":"Provia","whiteBalance":"Auto","dynamicRange":"DR100",
                      "highlight":"-1","shadow":"0","noiseReduction":"-2","sharpness":"0"]
        return ["id":id,"name":title,"zh":zh,"source":"https://fujixweekly.com/2026/01/01/"+id+"/",
                "author":"FilmShelf QA","articleAuthor":"FilmShelf QA","date":"2026-01-01",
                "settings":settings,"notes":[String](),"notesZH":[String](),"modelSettings":Object(),
                "zhText":"这是一套用于本地测试的示例配方。","enText":"An offline integration test example.",
                "photoID":photo,"samples":samples,"missingPhoto":photo.isEmpty,"models":["X-T2","X-T20","X-T3"],
                "groups":["III"],"group":"III","usbXT3":true,"approximate":false]
    }

    func fixtures() throws {
        guard CommandLine.arguments.count==2 else {finish("Pass the public app's Resources folder")}
        let demo=URL(fileURLWithPath:CommandLine.arguments[1])
        let catalog=try Catalog(demo.appendingPathComponent("recipes.sqlite"))
        guard catalog.rows.count>=2 && catalog.rows.allSatisfy({$0["original"] as? Bool == true}) else {
            finish("Only use the original public demo recipes for integration tests")
        }
        baseCount=catalog.rows.count
        let ui=resources.appendingPathComponent("UI")
        let camera=resources.appendingPathComponent("camera")
        let photos=library.appendingPathComponent("photos")
        let bin=stage.appendingPathComponent("MacOS")
        for dir in [ui, camera, photos, bin] { try fm.createDirectory(at:dir,withIntermediateDirectories:true) }
        for file in ["camera/profiles.json","recipes.sqlite","UI/photos"] {
            try fm.copyItem(at:demo.appendingPathComponent(file),to:resources.appendingPathComponent(file))
        }
        let source=URL(fileURLWithPath:fm.currentDirectoryPath).appendingPathComponent("App")
        for url in try fm.contentsOfDirectory(at:source,includingPropertiesForKeys:nil)
            where ["html","js","css"].contains(url.pathExtension) {
            try fm.copyItem(at:url,to:ui.appendingPathComponent(url.lastPathComponent))
        }
        for (row,name) in zip(catalog.rows,[cover,sample]) {
            let image=row["photoID"] as! String
            try fm.copyItem(at:ui.appendingPathComponent("photos/"+image+".jpg"),
                            to:photos.appendingPathComponent(name+".jpg"))
        }
        // Neither a malformed identifier nor a symlink should be served by the scheme.
        try fm.createSymbolicLink(at:photos.appendingPathComponent(String(repeating:"d",count:32)+".jpg"),
                                  withDestinationURL:photos.appendingPathComponent(cover+".jpg"))
        let coast=article("mock-coast","Mock Coast","海岸测试",photo:cover,samples:[sample,"../ignored"])
        let missing=article("mock-missing","Mock Missing","无样片测试",photo:"")
        let later=article("mock-new","Mock New","新增测试",photo:sample)
        for (file,stamp,rows) in [
            ("library.json","2026-01-01T10:00:00Z",[coast,missing]),
            ("next.json","2026-01-02T10:00:00Z",[coast,missing,later])
        ] {
            let manifest:Object=["version":1,"updated":stamp,"rows":rows,
                                 "cameras":["III":["X-T2","X-T20"],"Early IV":["X-T3"]]]
            try JSONSerialization.data(withJSONObject:manifest).write(to:library.appendingPathComponent(file))
        }
        // Exercise real WKScriptMessageHandler + Process, including SIGTERM and
        // newline-delimited replies. Gate completion on a local test-file signal.
        let helper=bin.appendingPathComponent("FilmUSB")
        let script="""
        #!/bin/sh
        set -eu
        test "$1" = -I && test "$2" = -S && test "$3" = -B || exit 2
        case "$4" in */syncfx/cli.py) ;; *) exit 2 ;; esac
        test "$6" = all
        cd "$5"
        if [ ! -f attempted ]; then
            trap 'echo "{\\"phase\\":\\"cancelled\\"}"; exit 0' TERM
            : > attempted
            echo '{"phase":"directory","current":5,"total":11}'
            echo '{"phase":"recipes","current":3,"total":10,"name":"Mock Coast <fixture>","downloaded":2}'
        else
            echo '{"phase":"photos","current":4,"total":8,"name":"Mock New"}'
        fi
        i=0
        while [ ! -f complete ] && [ "$i" -lt 240 ]; do
            /bin/sleep 0.05
            i=$((i+1))
        done
        test -f complete
        echo '{"phase":"saving"}'
        /bin/mv next.json library.json
        echo '{"phase":"done","updated":"2026-01-02T10:00:00Z","count":3,"added":1,"changed":0,"downloaded":1,"failed":0,"missing":1,"skipped":2}'
        """
        try script.write(to:helper,atomically:true,encoding:.utf8)
        try fm.setAttributes([.posixPermissions:0o700],ofItemAtPath:helper.path)
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        do {
            try fixtures()
            host=try Host(resources:resources,prefs:UserDefaults(suiteName:suite)!,library:library)
        } catch {finish(error.localizedDescription)}
        host.onLoaded={ [self] in run() }
        window=makeWindow(host)
        window.setContentSize(NSSize(width:1200,height:840))
        window.orderFrontRegardless()
    }

    func run() {
        let search="""
        const el=$('#search')
        el.value='mock'
        el.dispatchEvent(new Event('input',{bubbles:true}))
        """
        let hero="$('.hero img')?.naturalWidth>0"
        let first="filmshelf://sample/"+cover+".jpg"
        let second="filmshelf://sample/"+sample+".jpg"
        steps=[
            Step("loaded original and downloaded recipes", search, """
                 state.lang==='zh'&&state.rows.length===\(baseCount+2)&&state.updated==='2026-01-01T10:00:00Z'&&
                 document.querySelectorAll('.tile').length===2&&$('.syncLink').innerText.includes('检查更新')&&
                 $('.tile[data-id=mock-coast] img').src==='\(first)'&&$('.tile[data-id=mock-coast] img').naturalWidth>0&&
                 $('.tile[data-id=mock-missing] img').src.startsWith('data:image/')
                 """, "cached"),
            Step("the local photo scheme refuses symlinks and bad paths", """
                 window.rejected=0
                 for(const url of ['filmshelf://sample/'+('d'.repeat(32))+'.jpg','filmshelf://other/'+('a'.repeat(32))+'.jpg','filmshelf://sample/bad.jpg']){
                   const img=new Image()
                   img.onerror=()=>window.rejected++
                   img.src=url
                 }
                 ""","window.rejected===3"),
            Step("sample gallery and byline", "$('.tile[data-id=mock-coast]').click()", """
                 \(hero)&&$('.story').innerText.includes('FilmShelf QA')&&$('.story').innerText.includes('海岸测试')&&
                 $('.sampleNav').innerText.includes('1 / 2')&&$('[data-action=article]')!==null
                 ""","gallery"),
            Step("next image decodes locally","$('[data-action=sample][data-value=\"1\"]').click()",
                 "\(hero)&&$('.hero img').src==='\(second)'&&$('.sampleNav').innerText.includes('2 / 2')"),
            Step("zoom uses selected gallery image","$('.hero').click()",
                 "$('.zoom img')?.src==='\(second)'&&$('.zoom img').naturalWidth>0"),
            Step("language change keeps selected image","$('.zoom').click();$('.modalhead [data-action=language]').click()", """
                 state.lang==='en'&&\(hero)&&$('.hero img').src==='\(second)'&&$('.story').innerText.includes('offline integration test')
                 """),
            Step("gallery wraps", "$('[data-action=sample][data-value=\"1\"]').click()",
                 "\(hero)&&$('.hero img').src==='\(first)'&&$('.sampleNav').innerText.includes('1 / 2')"),
            Step("missing image fallback", "$('[data-action=close]').click();$('.tile[data-id=mock-missing]').click()",
                 "$('.noPhoto')?.innerText.includes('unavailable')&&!$('.hero')&&!$('.sampleNav')"),
            Step("English update dialog", "$('[data-action=close]').click();$('.syncLink').click()", """
                 $('#syncTitle')?.innerText==='Update recipes'&&$('#syncLive').innerText.includes('Last update')&&
                 !$('#allSamples').checked&&$('main').inert
                 """, "english"),
            Step("close without starting a download", "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))",
                 "$('#libraryPane').hidden&&!$('main').inert"),
            Step("start with all images enabled", """
                 $('[data-action=language][data-value=zh]').click()
                 $('.syncLink').click()
                 $('#allSamples').click()
                 $('[data-sync=start]').click()
                 """, """
                 $('#syncLive progress')?.value===3&&$('#syncLive progress').max===10&&
                 $('#syncLive').innerText.includes('Mock Coast <fixture>')&&!$('#syncLive fixture')&&
                 $('#allSamples').checked&&$('#allSamples').disabled&&!!$('#pauseFetch')
                 ""","progress"),
            Step("cancel the native subprocess", "$('#pauseFetch').click()", """
                 $('#syncLive')?.innerText.includes('已暂停')&&$('.syncLink').innerText.includes('继续下载')&&
                 $('#allSamples').checked&&!$('#allSamples').disabled&&state.rows.length===\(baseCount+2)
                 ""","paused"),
            Step("resume and show gallery progress", "$('[data-sync=start]').click()",
                 "$('#syncLive progress')?.value===4&&$('#syncLive').innerText.includes('下载文中样片')"),
            Step("browse during download", "$('#libraryPane .primary').click()", """
                 $('#libraryPane').hidden&&!$('main').inert&&$('.syncLink').innerText.includes('4 / 8')&&
                 document.querySelectorAll('.tile').length===2
                 """),
            Step("reopen progress","$('.syncLink').click()","$('#syncLive progress')?.value===4"),
            Step("reload the new catalog in place", "", """
                 state.rows.length===\(baseCount+3)&&state.updated==='2026-01-02T10:00:00Z'&&
                 $('#syncLive').innerText.includes('新增 1 套')&&$('#syncLive .syncWarn')&&
                 $('#syncLive').innerText.includes('非公开参数文章')&&!!$('.tile[data-id=mock-new]')
                 ""","complete"),
            Step("update dialog remains modal across catalog refresh", "$('#search').focus()", """
                 $('main').inert&&$('#side').inert&&document.activeElement!==$('#search')
                 """),
            Step("new item is searchable and available", """
                 $('#libraryPane .secondary').click()
                 $('.tile[data-id=mock-new]').click()
                 """, "\(hero)&&$('.hero img').src==='\(second)'&&$('.story h2').innerText==='Mock New'"),
            Step("escaped failure message and retry affordance", """
                 $('[data-action=close]').click()
                 window.libraryProgress({phase:'error',zh:'本地测试 <failure>',en:'Local test'})
                 $('.syncLink').click()
                 """, "$('#syncLive').innerText.includes('本地测试 <failure>')&&!$('#syncLive failure')&&$('[data-sync=start]').innerText==='重试'")
        ]
        next()
    }

    func next() {
        if current==steps.count {
            guard host.updateProcess==nil, host.catalog.recipe("mock-new") != nil,
                  host.studio.catalog.recipe("mock-new") != nil, host.prefs.string(forKey:"language")=="zh"
                  else {finish("Host did not refresh its native catalogs and test preferences")}
            finish()
        }
        let step=steps[current]
        if step.action.isEmpty {
            guard host.updateProcess?.isRunning == true else {finish("No running local fixture")}
            do {try Data().write(to:library.appendingPathComponent("complete"))} catch {finish(error.localizedDescription)}
        }
        web.evaluateJavaScript("(()=>{"+step.action+"})()"){ [self] _,error in
            if let error=error {finish(step.title+" "+String(describing:error))}
            check(step,tries:55)
        }
    }

    func check(_ step:Step,tries:Int) {
        DispatchQueue.main.asyncAfter(deadline:.now()+0.1) { [self] in
            web.evaluateJavaScript("!!("+step.expected+")") { [self] value,error in
                if let error=error {finish(step.title+" "+String(describing:error))}
                guard value as? Bool == true else {
                    if tries>0 {check(step,tries:tries-1);return}
                    web.evaluateJavaScript("document.body.innerText.slice(-650)") { [self] text,_ in
                        finish(step.title+" "+String(describing:text))
                    }
                    return
                }
                print("PASS",step.title)
                current+=1
                if step.snapshot.isEmpty {next();return}
                web.takeSnapshot(with:nil){ [self] image,error in
                    guard let data=image?.tiffRepresentation, let rep=NSBitmapImageRep(data:data),
                          let png=rep.representation(using:.png,properties:[:])
                    else {finish("Snapshot failed: "+String(describing:error))}
                    do {try png.write(to:output.appendingPathComponent(step.snapshot+".png"))}
                    catch {finish(error.localizedDescription)}
                    next()
                }
            }
        }
    }
}
