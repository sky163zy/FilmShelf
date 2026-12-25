import Foundation

/// Only native open events and the system file picker may introduce new URLs.
struct PhotoSelection {
    static let extensions = ["raf","jpg","jpeg","png","heic","tif","tiff"]
    private var urls: [String:URL] = [:]
    private var ids: [URL:String] = [:]

    mutating func add(_ choices:[URL]) -> [String] {
        var seen = Set<URL>()
        var result = [String]()
        for choice in choices where choice.isFileURL && Self.extensions.contains(choice.pathExtension.lowercased()) {
            let url = choice.standardizedFileURL
            guard seen.insert(url).inserted else {continue}
            let key = ids[url] ?? UUID().uuidString
            ids[url] = key
            urls[key] = url
            result.append(key)
        }
        return result
    }

    func lookup(_ key:String) -> URL? { urls[key] }

    mutating func remove(_ keys:[String]) {
        for key in keys {
            if let url = urls.removeValue(forKey:key) { ids.removeValue(forKey:url) }
        }
    }
}

struct ExportSize {
    let maxWidth:Int
    let maxHeight:Int
    func edge(width:Int,height:Int) -> Int {
        let full = max(width,height)
        let x = maxWidth > 0 ? full * maxWidth / width : full
        let y = maxHeight > 0 ? full * maxHeight / height : full
        return max(1,min(full,x,y))
    }
}
