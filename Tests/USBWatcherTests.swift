import AppKit

@main struct USBWatcherTests {
    static func main() {
        func camera(_ label: String, id: UInt64 = 11, vendor: Int = 0x04cb) -> CameraUSB? {
            CameraUSB.device(id: id, vendor: vendor, productNames: [label])
        }
        precondition(camera("FUJIFILM X-T3") == CameraUSB(id: 11, model: "X-T3"))
        precondition(camera(" fujifilm  x-t20  ")?.model == "X-T20")
        precondition(camera("X-T30")?.model == "X-T30")
        precondition(camera("X-T30 II")?.model == "X-T30 II")
        precondition(camera("FUJIFILM X-T200")?.model == "X-T200")
        precondition(camera("FUJIFILM X-H2S")?.model == "X-H2S")
        precondition(camera("FUJIFILM X-T3", vendor: 0x1234) == nil)
        precondition(camera("USB PTP Camera") == CameraUSB(id: 11, model: nil))
        precondition(camera("X-T3/X-T20")?.model == nil)
        precondition(camera("X-T3 fake")?.model == nil)
        precondition(camera("X-T3", id: 11) != camera("X-T3", id: 12))
        precondition(CameraUSB.device(id: 11, vendor: 0x04cb,
            productNames: ["Digital Camera", "FUJIFILM X-T20"])?.model == "X-T20")
        precondition(CameraUSB.device(id: 11, vendor: 0x04cb,
            productNames: ["X-T3", "X-T20"])?.model == nil)
        func fallback(_ pid: Int, _ names: [String] = [], vendor: Int = 0x04cb) -> CameraUSB? {
            CameraUSB.device(id: 11, vendor: vendor, productNames: names, productID: pid)
        }
        precondition(camera("FUJIFILM X-T2")?.model == "X-T2")
        precondition(fallback(0x02cd, ["USB PTP Camera"])?.model == "X-T2")
        precondition(fallback(0x02cd, ["X-T20"])?.model == nil)
        precondition(fallback(0x02d4)?.model == "X-T20")
        precondition(fallback(0x02dd, ["FUJIFILM Digital Camera"])?.model == "X-T3")
        precondition(fallback(0x02d4, ["USB PTP Camera"])?.model == "X-T20")
        precondition(fallback(0x02dd, ["X-T3"])?.model == "X-T3")
        precondition(fallback(0x02dd, ["X-T20"])?.model == nil)
        precondition(fallback(0x02d4, ["X-T3", "X-T20"])?.model == nil)
        precondition(fallback(0x02dd, ["X-T30 II"])?.model == nil)
        precondition(fallback(0x02dd, ["X-T3/X-T20"])?.model == nil)
        precondition(fallback(0x02dd, ["Not a camera"])?.model == nil)
        precondition(fallback(0x02dd, vendor: 0x1234) == nil)
        precondition(fallback(0x02ea)?.model == nil)

        precondition(camera("fujifilm finepix X10")?.model == "X10")
        precondition(camera("GFX-50S II")?.model == "GFX 50S II")
        precondition(camera("GFX 100 S II")?.model == "GFX100S II")
        precondition(camera("FUJIFILM XPRO 3")?.model == "X-Pro3")
        precondition(camera("XT30III")?.model == "X-T30 III")
        precondition(camera("X-T4 ES")?.model == "X-T4 ES")
        precondition(camera("X100VI")?.model == "X100VI")
        precondition(fallback(0x0305)?.model == "X100VI")
        precondition(fallback(0x02fc)?.model == "X-T5")
        precondition(fallback(0x02e4)?.model == "X-Pro3")
        precondition(fallback(0x02fc,["X-T3"])?.model == nil)
        precondition(fallback(0x0301)?.model == "GFX100S II")
        precondition(fallback(0x030c)?.model == "X-M5")
        var snapshots = 0
        var failures = 0
        let watcher = USBWatcher { cameras in
            precondition(Thread.isMainThread)
            precondition(cameras.map { $0.id } == Array(Set(cameras.map { $0.id })).sorted())
            snapshots += 1
        }
        watcher.onFailure = { failures += 1 }
        watcher.start()
        precondition(failures == 0 && snapshots == 1)
        watcher.start()
        precondition(snapshots == 2)
        NSWorkspace.shared.notificationCenter.post(name: NSWorkspace.didWakeNotification, object: nil)
        precondition(snapshots == 3)
        watcher.stop()
        watcher.stop()
        NSWorkspace.shared.notificationCenter.post(name: NSWorkspace.didWakeNotification, object: nil)
        precondition(snapshots == 3)
        watcher.start()
        watcher.stop()
        precondition(failures == 0 && snapshots == 4)
        print("PASS Fuji USB matching, exact product names, registry IDs, startup, refresh, wake, stop and restart")
    }
}
