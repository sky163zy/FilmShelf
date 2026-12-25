import AppKit

// Deterministic vector app icon. Coordinates are in a 1024 pt design square.
let dir = URL(fileURLWithPath:CommandLine.arguments[1])
func color(_ hex:Int)->NSColor {
    NSColor(srgbRed:CGFloat((hex >> 16)&255)/255,green:CGFloat((hex >> 8)&255)/255,blue:CGFloat(hex&255)/255,alpha:1)
}
func round(_ x:Int,_ y:Int,_ w:Int,_ h:Int,_ r:Int,_ c:Int) {
    color(c).setFill()
    NSBezierPath(roundedRect:NSRect(x:x,y:y,width:w,height:h),xRadius:CGFloat(r),yRadius:CGFloat(r)).fill()
}
func make(_ px:Int,_ name:String) throws {
    let buffer=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:px,pixelsHigh:px,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    let ctx=NSGraphicsContext(bitmapImageRep:buffer)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current=ctx
    ctx.cgContext.scaleBy(x:CGFloat(px)/1024,y:CGFloat(px)/1024)
    let bg=NSBezierPath(roundedRect:NSRect(x:92,y:92,width:840,height:840),xRadius:190,yRadius:190)
    let shadow=NSShadow()
    shadow.shadowOffset=NSSize(width:0,height:-14)
    shadow.shadowBlurRadius=22
    shadow.shadowColor=NSColor.black.withAlphaComponent(0.25)
    NSGraphicsContext.saveGraphicsState()
    shadow.set()
    color(0x133628).setFill()
    bg.fill()
    NSGraphicsContext.restoreGraphicsState()
    NSGradient(starting:color(0x0b3126),ending:color(0x277358))!.draw(in:bg,angle:85)
    round(465,309,331,404,35,0xf6efd7)
    round(484,382,312,258,0,0x142a25)
    for y in [330,660] {for x in stride(from:573,through:745,by:57) {round(x,y,32,34,7,0x17382d)}}
    round(318,732,147,65,15,0x12231f)
    round(335,764,109,17,6,0x4b6758)
    round(244,245,295,520,35,0x101e1b)
    round(256,290,271,421,14,0xfdf3d9)
    round(256,515,271,51,0,0xe37b40)
    round(256,463,271,52,0,0xe5b443)
    round(256,411,271,52,0,0x17916a)
    round(244,712,295,37,14,0x21362d)
    round(244,262,295,37,14,0x23352e)
    round(281,319,16,368,7,0xffffff)
    round(336,348,146,17,5,0x203630)
    NSGraphicsContext.restoreGraphicsState()
    try buffer.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent(name))
}
for size in [16,32,128,256,512] {
    let name="icon_\(size)x\(size)"
    try make(size,name+".png")
    try make(size*2,name+"@2x.png")
}
