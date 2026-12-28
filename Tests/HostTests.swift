import Foundation
import ImageIO
@main struct HostTests {
    static func main() throws {
        let path = URL(fileURLWithPath: CommandLine.arguments[1])
        let shelf = try Catalog(path.appendingPathComponent("recipes.sqlite"))
        let demo = CommandLine.arguments.contains("--public")
        if demo {
            precondition(shelf.rows.count == 8)
            let photos = path.appendingPathComponent("UI/photos")
            let files = try FileManager.default.contentsOfDirectory(atPath:photos.path)
            precondition(files.count == shelf.rows.count)
            for row in shelf.rows {
                precondition(row["original"] as? Bool == true && row["author"] as? String == "FilmShelf")
                precondition((row["zh"] as? String)?.isEmpty == false && (row["enText"] as? String)?.isEmpty == false)
                let key = row["id"] as! String
                precondition(key.hasPrefix("shelf-") && row["photoID"] as? String == key)
                let file = photos.appendingPathComponent(key+".jpg")
                guard let source = CGImageSourceCreateWithURL(file as CFURL, nil),
                      let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
                    preconditionFailure("Unreadable demo image: "+key)
                }
                precondition(image.width > 0 && image.height > 0)
            }
            print("PASS eight original bilingual examples with decodable JPEG illustrations")
            let temp=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at:temp,withIntermediateDirectories:true)
            defer {try? FileManager.default.removeItem(at:temp)}
            let file=temp.appendingPathComponent("配方.csv")
            try "name,filmSimulation,models\n春风,Provia,X-T3".write(to:file,atomically:true,encoding:.utf8)
            let result=try Host.exchange(shelf,path,temp,["action":"recipeImport"],file.path)
            guard let rows=result["rows"] as? [Object], rows.count==9, let id=rows.last?["id"] as? String else {throw ShelfError.catalog}
            let saved=try Host.exchange(shelf,path,temp,["action":"recipeExport","ids":[id],"format":"json"],temp.appendingPathComponent("copy.json").path)
            precondition(saved["count"] as? Int == 1)
            print("PASS native helper CSV import and JSON export")
        }
        precondition(shelf.cameras["III"]?.contains("X-T2") == true)
        precondition(shelf.cameras["III"]?.contains("X-T20") == true)
        precondition(shelf.cameras["Early IV"]?.contains("X-T3") == true)
        let models = shelf.cameras.values.flatMap { $0 }
        for model in models {
            let usb = CameraUSB.device(id: 1, vendor: CameraUSB.fujiVendor, productNames: ["FUJIFILM "+model.uppercased()])
            precondition(usb?.model == model, "USB model mismatch: "+model)
            let ptp = CameraIdentity(response:["ok":true,"model":model.uppercased()])
            precondition(ptp.model == model)
            precondition(shelf.rows.contains{ ($0["models"] as? [String])?.contains(model)==true })
        }
        print("PASS USB and PTP identifiers for",models.count,"camera profiles")
        precondition(shelf.recipe("foo") == nil)
        for doc in ["SOURCES.md", "DISCLAIMER.md"] {
            precondition(FileManager.default.fileExists(atPath: path.appendingPathComponent("docs/"+doc).path))
        }
        let checked = try USB(resources: path).execute(["action":"diagnose"])
        precondition(checked["slotCount"] as? Int == 7 && checked["ok"] as? Bool == true)
        let supported=checked["profiles"] as! [String:Object]
        precondition(supported.count>=27 && supported.keys.allSatisfy{ models.contains($0) })
        for name in ["X-T2","X-T3","X-T20"] {precondition(supported[name]?["count"] as? Int == 7)}
        print("PASS bundled SQLite, USB runtime and profiles:",supported.count)
    }
}
