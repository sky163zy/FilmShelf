import AppKit
import IOKit

struct CameraUSB: Equatable {
    static let fujiVendor = 0x04cb
    let id: UInt64
    let model: String?

    // Display hints only. Source: https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/library.c
    // Unambiguous product IDs help when the camera reports only a generic USB name.
    // 0x02ea is shared. Do not infer the model from it or from conflicting labels.
    private static let products = [
        0x0263:"X10", 0x026e:"X-S1", 0x0283:"X-E1", 0x0288:"XF1",
        0x02a6:"X20", 0x02b5:"X-E2", 0x02b6:"X-M1", 0x02ba:"X70",
        0x02bf:"X-T1", 0x02c1:"X30", 0x02c6:"X-A2", 0x02c8:"X-T10",
        0x02cb:"X-Pro2", 0x02cd:"X-T2", 0x02d1:"X100F", 0x02d3:"GFX 50S",
        0x02d4:"X-T20", 0x02d5:"X-A5", 0x02d6:"X-E3", 0x02d7:"X-H1",
        0x02dc:"GFX 50R", 0x02dd:"X-T3", 0x02de:"GFX100", 0x02e3:"X-T30",
        0x02e4:"X-Pro3", 0x02e5:"X100V", 0x02e6:"X-T4", 0x02e8:"X-E4",
        0x02f0:"X-H2S", 0x02f2:"X-H2", 0x02f7:"X-S20", 0x02fc:"X-T5",
        0x02fe:"GFX100 II", 0x0301:"GFX100S II", 0x0305:"X100VI",
        0x0306:"X-T50", 0x030c:"X-M5", 0x0313:"X-E5"
    ]
    private static let genericNames: Set<String> = [
        "", "FUJIFILM", "CAMERA", "DIGITAL CAMERA", "DIGITAL STILL CAMERA", "USB CAMERA",
        "USB DIGITAL CAMERA", "PTP", "PTP CAMERA", "USB PTP CAMERA", "USB PTP", "MTP",
        "USB MASS STORAGE DEVICE", "MASS STORAGE", "USB DEVICE", "USB RAW CONVERTER"
    ]

    private static func clean(_ value:String) -> String {
        var name=value.uppercased().split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
        for brand in ["FUJIFILM ","FINEPIX "] where name.hasPrefix(brand) {
            name.removeFirst(brand.count)
        }
        return name
    }

    /// Keep suffixes intact. X-T3, X-T30 and X-T30 III are different bodies.
    static func canonical(_ label:String) -> String? {
        let key=clean(label).replacingOccurrences(of:" ",with:"").replacingOccurrences(of:"-",with:"")
        if key.range(of:#"^X([QF]?[0-9]{1,3}(S|T|F|V|VI)?)$"#,options:.regularExpression) != nil {return key}
        if key=="GFXETERNA55" {return "GFX ETERNA 55"}
        if key=="XT4ES" {return "X-T4 ES"}
        if key.range(of:#"^X(T|E|A|H|S|M|PRO)[0-9]{1,3}S?(II|III)?$"#,options:.regularExpression) != nil {
            let name="X-"+String(key.dropFirst()).replacingOccurrences(of:"PRO",with:"Pro")
            return name.replacingOccurrences(of:"II",with:" II")
        }
        if key.range(of:#"^GFX(50|100)(R|S|RF)?(II)?$"#,options:.regularExpression) != nil {
            return key.replacingOccurrences(of:"GFX50",with:"GFX 50").replacingOccurrences(of:"II",with:" II")
        }
        return nil
    }

    static func device(id: UInt64, vendor: Int, productNames: [String], productID: Int? = nil) -> CameraUSB? {
        guard vendor == fujiVendor else {return nil}
        let labels=Set(productNames.map(clean)).subtracting(genericNames)
        let product=productID.flatMap {products[$0]}
        if labels.isEmpty {return CameraUSB(id:id,model:product)}
        let matches=labels.compactMap(canonical)
        guard matches.count==labels.count, Set(matches).count==1, let model=matches.first,
              product==nil || product==model else {return CameraUSB(id:id,model:nil)}
        return CameraUSB(id:id,model:model)
    }
}

/// Main-run-loop observer. Only looks at USB registry entries, without opening
/// any device, claiming its interfaces or initiating a camera session.
final class USBWatcher {
    private let onChange: ([CameraUSB]) -> Void
    var onFailure: (() -> Void)?
    private var port: IONotificationPortRef?
    private var iterators = [io_iterator_t]()
    private var wake: NSObjectProtocol?
    private var last: [CameraUSB]?

    init(onChange: @escaping ([CameraUSB]) -> Void) { self.onChange = onChange }
    deinit { stop() }

    private static func matching() -> CFDictionary? {
        guard let matching = IOServiceMatching("IOUSBHostDevice") else { return nil }
        let dictionary = matching as NSMutableDictionary
        dictionary[kIOPropertyMatchKey] = ["idVendor": CameraUSB.fujiVendor]
        return matching
    }

    private static func drain(_ iterator: io_iterator_t, visit: (io_service_t) -> Void = { _ in }) {
        // Matching notifications are armed only once the iterator is exhausted.
        while true {
            let entry = IOIteratorNext(iterator)
            if entry == IO_OBJECT_NULL { return }
            visit(entry)
            IOObjectRelease(entry)
        }
    }

    private static let changed: IOServiceMatchingCallback = { context, iterator in
        guard let context = context else { return }
        let watcher = Unmanaged<USBWatcher>.fromOpaque(context).takeUnretainedValue()
        USBWatcher.drain(iterator)
        watcher.refresh(force: false)
    }

    private func failed() {
        stop()
        onFailure?()
    }

    func start() {
        precondition(Thread.isMainThread)
        if port != nil { refresh(force: true); return }
        guard let notify = IONotificationPortCreate(kIOMasterPortDefault) else { failed(); return }
        port = notify
        guard let source = IONotificationPortGetRunLoopSource(notify)?.takeUnretainedValue() else {
            failed(); return
        }
        CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        for event in [kIOTerminatedNotification, kIOFirstMatchNotification] {
            var iterator = io_iterator_t()
            guard let matching = Self.matching(),
                  IOServiceAddMatchingNotification(notify, event, matching, Self.changed,
                    Unmanaged.passUnretained(self).toOpaque(), &iterator) == KERN_SUCCESS else {
                failed(); return
            }
            iterators.append(iterator)
            Self.drain(iterator)
        }
        wake = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification, object: nil, queue: .main
        ) { [weak self] _ in self?.refresh(force: true) }
        refresh(force: true)
    }

    func stop() {
        if let observer = wake { NSWorkspace.shared.notificationCenter.removeObserver(observer) }
        wake = nil
        for iterator in iterators { IOObjectRelease(iterator) }
        iterators.removeAll()
        if let notify = port { IONotificationPortDestroy(notify) }
        port = nil
        last = nil
    }

    private func refresh(force: Bool) {
        guard port != nil else { return }
        var iterator = io_iterator_t()
        guard let matching = Self.matching(),
              IOServiceGetMatchingServices(kIOMasterPortDefault, matching, &iterator) == KERN_SUCCESS
        else { failed(); return }
        defer { IOObjectRelease(iterator) }
        var devices = [CameraUSB]()
        Self.drain(iterator) { service in
            func property(_ key: String) -> AnyObject? {
                IORegistryEntryCreateCFProperty(service, key as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue()
            }
            var id: UInt64 = 0
            guard IORegistryEntryGetRegistryEntryID(service, &id) == KERN_SUCCESS,
                  let vendor = property("idVendor") as? NSNumber else { return }
            let names = ["USB Product Name", "kUSBProductString", "Product Name", "model"]
                .compactMap { property($0) as? String }
            let productID = (property("idProduct") as? NSNumber)?.intValue
            if let camera = CameraUSB.device(id: id, vendor: vendor.intValue, productNames: names, productID: productID) {
                devices.append(camera)
            }
        }
        devices.sort { $0.id < $1.id }
        if force || devices != last {
            last = devices
            onChange(devices)
        }
    }
}
