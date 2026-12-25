import Foundation

struct CameraIdentity {
    let status:String
    var model = ""
    var firmware = ""
    var reason = ""

    init(status:String, model:String="", firmware:String="", reason:String="") {
        self.status=status
        self.model=CameraUSB.canonical(model) ?? model
        self.firmware=firmware
        self.reason=reason
    }

    init(response:[String:Any]) {
        if response["ok"] as? Bool == true, let model=response["model"] as? String, !model.isEmpty {
            self.init(status:"connected",model:model,firmware:response["firmware"] as? String ?? "")
        } else {
            let code=response["code"] as? String ?? "usb"
            self.init(status:["multiple","offline"].contains(code) ? code : "unknown",reason:code)
        }
    }

    var message:[String:Any] {["status":status,"model":model,"firmware":firmware,"reason":reason]}
}

/// A revision belongs to one observed USB connection. Disconnects, wakeups and
/// rescans invalidate pending probes and any preview for the previous connection.
final class CameraLink {
    typealias Probe = (@escaping (CameraIdentity)->Void)->Void
    private let probe:Probe
    private let publish:(CameraIdentity)->Void
    private(set) var current=CameraIdentity(status:"offline")
    private(set) var revision=0
    private let supported:Set<String>
    var canTransfer:Bool {current.status=="connected" && supported.contains(current.model)}

    init(supported:Set<String>,probe:@escaping Probe, publish:@escaping (CameraIdentity)->Void) {
        self.supported=supported
        self.probe=probe
        self.publish=publish
    }

    private func set(_ value:CameraIdentity) {
        current=value
        publish(value)
    }

    func update(_ devices:[CameraUSB]?) {
        precondition(Thread.isMainThread)
        revision += 1
        if let devices=devices {
            if devices.isEmpty {set(CameraIdentity(status:"offline"));return}
            guard devices.count==1 else {set(CameraIdentity(status:"multiple"));return}
            if let model=devices[0].model {
                set(CameraIdentity(status:"connected",model:model))
                return
            }
        }
        // A device with a generic name can be identified by PTP without
        // opening a backup session. Retry once if it is still starting up.
        set(CameraIdentity(status:"identifying"))
        identify(revision, retry:devices != nil)
    }

    private func identify(_ version:Int, retry:Bool) {
        probe { [weak self] result in
            guard let self=self,self.revision==version else {return}
            if retry && ["unknown","offline"].contains(result.status) {
                DispatchQueue.main.asyncAfter(deadline:.now()+1.4) { [weak self] in
                    guard let self=self,self.revision==version else {return}
                    self.identify(version,retry:false)
                }
                return
            }
            self.set(result)
        }
    }
}
