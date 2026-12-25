import Foundation
@main struct ImportTests {
    static func main() {
        var list = PhotoSelection()
        let folder = URL(fileURLWithPath:"/tmp",isDirectory:true)
        let a = folder.appendingPathComponent("胶片 1.RAF")
        let b = folder.appendingPathComponent("相同照片名/胶片 1.raf")
        let ids = list.add([a, a, b,folder.appendingPathComponent("a.py"),URL(string:"https://example.org/secret.raf")!])
        precondition(ids.count == 2 && ids[0] != ids[1])
        precondition(list.add([a]) == [ids[0]])
        precondition(list.lookup(ids[0]) == a.standardizedFileURL)
        precondition(list.lookup(a.path) == nil)
        list.remove([ids[0]])
        precondition(list.lookup(ids[0]) == nil && list.lookup(ids[1]) != nil)
        let combined=ExportSize(maxWidth:1920,maxHeight:1080)
        precondition(combined.edge(width:6000,height:4000)==1620)
        precondition(combined.edge(width:4000,height:6000)==1080)
        precondition(combined.edge(width:640,height:480)==640)
        precondition(ExportSize(maxWidth:0,maxHeight:0).edge(width:6240,height:4160)==6240)
        precondition(ExportSize(maxWidth:1440,maxHeight:0).edge(width:4000,height:6000)==2160)
        print("PASS photo identity, duplicate import, scoped access, landscape, portrait, no upscaling")
    }
}
