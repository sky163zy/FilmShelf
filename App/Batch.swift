import Foundation
import Darwin

struct BatchItem {
    let source: URL
    let recipeID: String
    let settings: [String: String]
}

struct BatchProgress {
    let completed: Int
    let total: Int
    let source: URL
    let output: URL?
    let error: String?
}

struct BatchReport {
    let outputs: [URL]
    let failures: [BatchProgress]
    let cancelled: Bool
}

/// A one-shot batch. Decode only one full-resolution photo at a time.
/// All progress and completion callbacks arrive on the main queue.
final class BatchExport {
    typealias Renderer = (URL, [String: String], Int, Int) throws -> Data
    private static let queue = DispatchQueue(label: "local.filmshelf.xt3.export", qos: .userInitiated)
    private enum State { case idle, running, cancelling, finished }
    private let lock = NSLock()
    private var state = State.idle

    func cancel() {
        lock.lock()
        if state == .running { state = .cancelling }
        lock.unlock()
    }

    private var stopping: Bool {
        lock.lock()
        defer { lock.unlock() }
        return state == .cancelling
    }

    /// Pass a long edge of zero for original dimensions. The renderer owns
    /// orientation, downsampling (never upsampling), and JPEG compression.
    @discardableResult
    func start(items: [BatchItem], directory: URL, longEdge: Int, quality: Int,
               render: @escaping Renderer, progress: @escaping (BatchProgress) -> Void,
               completion: @escaping (BatchReport) -> Void) -> Bool {
        guard !items.isEmpty, directory.isFileURL, longEdge >= 0, (1...100).contains(quality),
              items.allSatisfy({ $0.source.isFileURL }) else { return false }
        lock.lock()
        defer { lock.unlock() }
        guard state == .idle else { return false }
        state = .running
        Self.queue.async { [self] in
            var outputs = [URL]()
            var failures = [BatchProgress]()
            for (index, item) in items.enumerated() {
                if stopping { break }
                let event: BatchProgress? = autoreleasepool {
                    do {
                        let jpeg = try render(item.source, item.settings, longEdge, quality)
                        guard !stopping else { return nil }
                        guard !jpeg.isEmpty else { throw CocoaError(.fileWriteUnknown) }
                        guard let url = try publish(jpeg, item: item, directory: directory) else { return nil }
                        return BatchProgress(completed: index + 1, total: items.count, source: item.source,
                                             output: url, error: nil)
                    } catch {
                        return BatchProgress(completed: index + 1, total: items.count, source: item.source,
                                             output: nil, error: error.localizedDescription)
                    }
                }
                guard let result = event else { break }
                if let url = result.output { outputs.append(url) } else { failures.append(result) }
                DispatchQueue.main.async { progress(result) }
            }
            let report = BatchReport(outputs: outputs, failures: failures,
                                     cancelled: outputs.count + failures.count < items.count)
            lock.lock()
            state = .finished
            lock.unlock()
            DispatchQueue.main.async { completion(report) }
        }
        return true
    }

    private static func safePart(_ original: String, limit: Int) -> String {
        let forbidden = CharacterSet.controlCharacters.union(CharacterSet(charactersIn: "/:"))
        let cleaned = original.components(separatedBy: forbidden).joined(separator: "-")
            .trimmingCharacters(in: CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: ".")))
        var value = ""
        for character in cleaned {
            if value.utf8.count + character.utf8.count > limit { break }
            value.append(character)
        }
        return value.isEmpty ? "photo" : value
    }

    /// Stage beside the destination. RENAME_EXCL makes the final move atomic
    /// even if another application creates a file during rendering.
    private func publish(_ jpeg: Data, item: BatchItem, directory: URL) throws -> URL? {
        let name = Self.safePart(item.source.deletingPathExtension().lastPathComponent, limit: 155)
        let recipe = Self.safePart(item.recipeID, limit: 70)
        let temporary = directory.appendingPathComponent(".filmshelf-\(UUID().uuidString).tmp")
        try jpeg.write(to: temporary, options: .withoutOverwriting)
        defer { try? FileManager.default.removeItem(at: temporary) }

        var number = 1
        while !stopping {
            let suffix = number == 1 ? "" : "-\(number)"
            let url = directory.appendingPathComponent("\(name)-\(recipe)\(suffix).jpg")
            number += 1
            if renamex_np(temporary.path, url.path, UInt32(RENAME_EXCL)) == 0 { return url }
            let code = errno
            if code == EEXIST || code == EISDIR { continue }
            if code == ENOTSUP || code == EINVAL || code == ENOSYS {
                // Some removable and network volumes lack exclusive rename.
                do {
                    try jpeg.write(to: url, options: .withoutOverwriting)
                    return url
                } catch CocoaError.fileWriteFileExists {
                    continue
                }
            }
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(code))
        }
        return nil
    }
}
