import Foundation

@main struct BatchTests {
    static func awaitReport(_ run: (@escaping (BatchReport) -> Void) -> Void) -> BatchReport {
        var report: BatchReport?
        run { result in
            precondition(Thread.isMainThread && report == nil)
            report = result
        }
        let deadline = Date().addingTimeInterval(10)
        while report == nil && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        guard let done = report else { fatalError("Timed out waiting for export") }
        return done
    }

    static func main() throws {
        let fm = FileManager.default
        let root = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try fm.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: root) }
        let raw = root.appendingPathComponent("海.边.RAF")
        let existing = root.appendingPathComponent("海.边-film.jpg")
        let collision = root.appendingPathComponent("海.边-film-2.jpg")
        try Data("untouched RAW".utf8).write(to: raw)
        try Data("existing JPEG".utf8).write(to: existing)
        try fm.createSymbolicLink(at: collision, withDestinationURL: raw)
        let color = BatchItem(source: raw, recipeID: "film", settings: ["color": "2"])
        let mono = BatchItem(source: raw, recipeID: "mono", settings: ["color": "-2"])
        let bad = BatchItem(source: raw, recipeID: "broken", settings: [:])
        let export = BatchExport()
        for (items, edge, quality) in [([], 0, 100), ([mono], -1, 90), ([mono], 0, 101), ([mono], 0, 0)] {
            let started = export.start(items: items, directory: root, longEdge: edge, quality: quality,
                                       render: { _,_,_,_ in fatalError() },
                                       progress: { _ in fatalError() }, completion: { _ in fatalError() })
            precondition(!started)
        }
        var events = [BatchProgress]()
        let report = awaitReport { complete in
            let started = export.start(items: [color, bad, mono, color], directory: root, longEdge: 1600, quality: 87,
                render: { source, settings, edge, quality in
                    precondition(!Thread.isMainThread && source == raw && edge == 1600 && quality == 87)
                    guard let value = settings["color"] else { throw CocoaError(.fileReadCorruptFile) }
                    return Data(value.utf8)
                }, progress: { event in
                    precondition(Thread.isMainThread && event.total == 4 && event.source == raw)
                    events.append(event)
                }, completion: complete)
            precondition(started)
            let twice = export.start(items: [mono], directory: root, longEdge: 0, quality: 100,
                render: { _,_,_,_ in fatalError() }, progress: { _ in fatalError() }, completion: { _ in fatalError() })
            precondition(!twice)
        }
        precondition(!report.cancelled && report.failures.count == 1 && report.failures[0].completed == 2)
        precondition(events.map { $0.completed } == [1,2,3,4])
        precondition(events[1].error != nil && events[1].output == nil)
        precondition(report.outputs == events.compactMap { $0.output })
        precondition(report.outputs.map { $0.lastPathComponent } == ["海.边-film-3.jpg","海.边-mono.jpg","海.边-film-4.jpg"])
        let results = try report.outputs.map { try String(contentsOf: $0, encoding: .utf8) }
        precondition(results == ["2","-2","2"])
        let oldData = try [raw, existing, collision].map { try String(contentsOf: $0, encoding: .utf8) }
        precondition(oldData == ["untouched RAW","existing JPEG","untouched RAW"])

        let odd = BatchItem(source: raw, recipeID: "../../bad:\nkey", settings: [:])
        let item = BatchItem(source: raw, recipeID: String(repeating: "测试", count: 100), settings: [:])
        let safe = awaitReport { complete in
            BatchExport().start(items: [odd, item], directory: root, longEdge: 0, quality: 1, render: { _,_,edge,quality in
                precondition(edge == 0 && quality == 1)
                return Data([0x01])
            }, progress: { _ in }, completion: complete)
        }
        precondition(safe.outputs.count == 2)
        for url in safe.outputs {
            precondition(url.deletingLastPathComponent().standardizedFileURL == root.standardizedFileURL)
            precondition(url.lastPathComponent.utf8.count <= 255 && !url.lastPathComponent.contains(":"))
        }

        let cancel = BatchExport()
        let stopped = awaitReport { complete in
            cancel.start(items: [color, mono, color], directory: root, longEdge: 0, quality: 100, render: { _, settings, _,_ in
                if settings["color"] == "-2" { cancel.cancel() }
                return Data([0x02])
            }, progress: { event in precondition(event.completed == 1) }, completion: complete)
        }
        precondition(stopped.cancelled && stopped.outputs.count == 1 && stopped.failures.isEmpty)
        let leftovers = try fm.contentsOfDirectory(atPath: root.path)
        precondition(leftovers.count == 9)
        print("PASS batch validation, per-photo settings, failure recovery, ordered progress, collision safety, Unicode filenames, cancellation")
    }
}
