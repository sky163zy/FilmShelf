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
        } else {
            precondition(shelf.rows.count >= 459)
            let gold = shelf.recipe("kodak-gold-200")!
            precondition(gold["zh"] as? String == "柯达金 200")
            precondition((gold["settings"] as? [String:String])?["wbRed"] == "+4")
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
