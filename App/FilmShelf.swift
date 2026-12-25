import AppKit
import SwiftUI

func makeWindow(_ host:Host) -> NSWindow {
    let screen=NSScreen.main?.visibleFrame.size ?? NSSize(width:1280,height:800)
    let rect=NSRect(x:0,y:0,width:min(1260,screen.width-54),height:min(885,screen.height-44))
    let window=NSWindow(contentRect:rect,styleMask:[.titled,.closable,.miniaturizable,.resizable,.fullSizeContentView],backing:.buffered,defer:false)
    window.title="富士胶片库  ·  FilmShelf"
    window.titlebarAppearsTransparent=true
    window.titleVisibility = .hidden
    window.isReleasedWhenClosed=false
    window.appearance=NSAppearance(named:.aqua)
    window.contentView=NSHostingView(rootView:ShelfView(host:host).edgesIgnoringSafeArea(.all))
    window.setContentSize(rect.size)
    window.minSize=NSSize(width:900,height:620)
    window.center()
    return window
}

final class FilmApp: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!
    var host: Host!
    private var pending = [URL]()
    private var ready = false
    func application(_ sender:NSApplication, openFiles filenames:[String]) {
        if host?.busy == true || host?.studio.exporting == true {
            sender.reply(toOpenOrPrint:.failure)
            return
        }
        let urls=filenames.map { URL(fileURLWithPath:$0) }
        if ready {host.studio.add(urls);window.makeKeyAndOrderFront(nil)}
        else {pending.append(contentsOf:urls)}
        sender.reply(toOpenOrPrint:.success)
    }
    func applicationDidFinishLaunching(_ notification:Notification) {
        do {
            host=try Host(resources:Bundle.main.resourceURL!)
        } catch {
            let a=NSAlert()
            a.messageText="无法读取本地配方库 / Could not open the offline library"
            a.informativeText="请重新构建应用。Please rebuild FilmShelf."
            a.runModal()
            NSApp.terminate(nil)
            return
        }
        host.onLanguageChange={ [weak self] in self?.installMenu() }
        host.onLoaded={ [weak self] in
            guard let self=self else {return}
            self.ready=true
            self.host.monitorCameras()
            if !self.pending.isEmpty {
                self.host.studio.add(self.pending)
                self.pending.removeAll()
            }
        }
        installMenu()
        window=makeWindow(host)
        window.delegate=self
        window.setFrameAutosaveName("FilmShelf")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
    }
    private func installMenu() {
        let menu=NSMenu()
        func addGroup(_ name:String,_ items:[(String,Selector,String)]) {
            let top=NSMenuItem()
            menu.addItem(top)
            let group=NSMenu(title:name)
            top.submenu=group
            for (label,action,key) in items {
                let item=group.addItem(withTitle:label,action:action,keyEquivalent:key)
                if ["f","1","2","3","o"].contains(key) {item.target=self}
            }
        }
        let en=host.prefs.string(forKey:"language")=="en"
        addGroup("FilmShelf",[(en ? "About FilmShelf":"关于富士胶片库",#selector(NSApplication.orderFrontStandardAboutPanel(_:)),""),
                              (en ? "Hide":"隐藏",#selector(NSApplication.hide(_:)),"h"),
                              (en ? "Quit FilmShelf":"退出富士胶片库",#selector(NSApplication.terminate(_:)),"q")])
        addGroup(en ? "File":"文件",[(en ? "Open Photos…":"打开照片…",#selector(openPhotos),"o")])
        addGroup(en ? "Edit":"编辑",[(en ? "Cut":"剪切",#selector(NSText.cut(_:)),"x"),(en ? "Copy":"拷贝",#selector(NSText.copy(_:)),"c"),
            (en ? "Paste":"粘贴",#selector(NSText.paste(_:)),"v"),(en ? "Select All":"全选",#selector(NSText.selectAll(_:)),"a"),
            (en ? "Find Recipe":"搜索配方",#selector(findRecipe),"f")])
        addGroup(en ? "Window":"窗口",[(en ? "Library":"配方库",#selector(goLibrary),"1"),(en ? "Camera":"我的相机",#selector(goCamera),"2"),
            (en ? "RAW Studio":"RAW 冲洗",#selector(goStudio),"3"),
            (en ? "Minimize":"最小化",#selector(NSWindow.performMiniaturize(_:)),"m"),(en ? "Close":"关闭",#selector(NSWindow.performClose(_:)),"w")])
        NSApp.mainMenu=menu
    }
    @objc func findRecipe(){host.web?.evaluateJavaScript("shortcut('find')")}
    @objc func goLibrary(){host.web?.evaluateJavaScript("shortcut('all')")}
    @objc func goCamera(){host.web?.evaluateJavaScript("shortcut('camera')")}
    @objc func goStudio(){host.web?.evaluateJavaScript("shortcut('studio')")}
    @objc func openPhotos(){host.web?.evaluateJavaScript("shortcut('open')")}
    func windowShouldClose(_ sender:NSWindow) -> Bool {
        if host.busy || host.studio.exporting {NSSound.beep();return false}
        return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool {true}
    func applicationShouldTerminate(_ sender:NSApplication) -> NSApplication.TerminateReply {
        if host?.busy == true || host?.studio.exporting == true {return .terminateCancel}
        host?.cancelLibraryUpdate()
        return .terminateNow
    }
}
