import CoreImage
import Foundation
import ImageIO

enum DevelopError: Error, LocalizedError {
    case input, unsupported, raw, decode, encode, size, quality, simulation
    private var message: (String,String) {
        switch self {
        case .input: return ("无法读取文件，请确认照片仍在原位置。", "Could not read the file. Check its location.")
        case .unsupported: return ("请选择 RAF、JPEG、PNG、HEIC 或 TIFF 照片。", "Choose a RAF, JPEG, PNG, HEIC or TIFF photo.")
        case .raw: return ("macOS 无法解码这张 RAF 的原始数据。请检查文件和系统 RAW 支持。", "macOS could not decode the RAF sensor data. Check the file and system RAW support.")
        case .decode: return ("无法解码这张照片，请检查文件是否完整。", "Unable to decode this photo. Check that the file is complete.")
        case .encode: return ("无法生成 JPEG，请降低导出尺寸后重试。", "Could not render a JPEG. Try a smaller size.")
        case .size: return ("照片尺寸无效。", "Invalid image dimensions.")
        case .quality: return ("JPEG 质量应为 1 至 100。", "JPEG quality must be between 1 and 100.")
        case .simulation: return ("无法识别配方中的胶片模拟。", "Unknown film simulation in this recipe.")
        }
    }
    var zh: String { message.0 }
    var en: String { message.1 }
    var errorDescription: String? { zh }
}

struct DevelopInfo {
    let width:Int
    let height:Int
    let isRaw:Bool

    func scaled(_ edge:Int) throws -> CGSize {
        guard edge>=0, width>0, height>0, width<=65535, height<=65535,
              width*height<=200_000_000 else { throw DevelopError.size }
        let longest=max(width,height)
        guard edge>0, edge<longest else { return CGSize(width:width,height:height) }
        let scale=Double(edge)/Double(longest)
        return CGSize(width:max(1,Int((Double(width)*scale).rounded())),
                      height:max(1,Int((Double(height)*scale).rounded())))
    }
}

struct DevelopPreview {
    let original:Data
    let processed:Data
    let width:Int
    let height:Int
}

/// Reuse on a serial rendering queue. Only the latest reduced, neutral frame is retained.
final class Develop {
    private static let linear=CGColorSpace(name:CGColorSpace.extendedLinearSRGB)!
    private static let output=CGColorSpace(name:CGColorSpace.sRGB)!
    private let context=CIContext(options:[.cacheIntermediates:false, .workingColorSpace:Develop.linear])
    private struct Source {
        let dimensions:DevelopInfo
        let frame:CIImage
        let temperature:Float
    }
    private struct PreviewKey:Equatable {
        let url:URL
        let edge:Int
        let modified:Date?
        let length:Int?
    }
    private var cache:(key:PreviewKey, source:Source, original:Data)?

    func clear() {
        cache=nil
        context.clearCaches()
    }

    // A partial copy can retain a perfectly good embedded JPEG, and ImageIO may
    // then report a complete file. Check the big-endian offset/length of the
    // sensor-data block in the RAF directory before asking Core Image to open it.
    private func checkRawData(_ url:URL) throws {
        guard let file=try? FileHandle(forReadingFrom:url) else { throw DevelopError.input }
        defer { try? file.close() }
        guard let header=try? file.read(upToCount:108), header.count==108,
              header.starts(with:"FUJIFILMCCD-RAW ".utf8),
              let length=try? file.seekToEnd() else { throw DevelopError.raw }
        let start=header[100..<104].reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }
        let count=header[104..<108].reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }
        guard start>=108, count>0, start+count<=length else { throw DevelopError.raw }
    }

    private func input(_ url:URL) throws -> (CGImageSource,DevelopInfo) {
        guard url.isFileURL, FileManager.default.isReadableFile(atPath:url.path) else { throw DevelopError.input }
        let suffix=url.pathExtension.lowercased()
        let raw=suffix=="raf"
        guard raw || ["jpg","jpeg","png","heic","heif","tiff","tif"].contains(suffix) else {
            throw DevelopError.unsupported
        }
        if raw { try checkRawData(url) }
        let bad:DevelopError=raw ? .raw:.decode
        guard let source=CGImageSourceCreateWithURL(url as CFURL,[kCGImageSourceShouldCache:false] as CFDictionary),
              let uti=CGImageSourceGetType(source) as String?,
              let properties=CGImageSourceCopyPropertiesAtIndex(source,0,nil) as? [String:Any],
              let w=properties[kCGImagePropertyPixelWidth as String] as? Int,
              let h=properties[kCGImagePropertyPixelHeight as String] as? Int else { throw bad }
        // CIFilter(imageURL:) alone will accept a JPEG masquerading as RAF.
        if raw {
            guard uti=="com.fuji.raw-image" else { throw DevelopError.raw }
        } else {
            guard ["public.jpeg","public.png","public.heic","public.heif","public.tiff"].contains(uti) else {
                throw DevelopError.unsupported
            }
        }
        let rotated=(5...8).contains(properties[kCGImagePropertyOrientation as String] as? Int ?? 1)
        let meta=DevelopInfo(width:rotated ? h:w,height:rotated ? w:h,isRaw:raw)
        _=try meta.scaled(0)
        return (source,meta)
    }

    func info(_ url:URL) throws -> DevelopInfo { try input(url).1 }

    /// Only the thumbnail strip may use a RAF's embedded JPEG.
    func thumbnail(_ url:URL,maxEdge:Int) throws -> Data {
        let (src,meta)=try input(url)
        guard maxEdge>0 else {throw DevelopError.size}
        let opts:[CFString:Any]=[kCGImageSourceCreateThumbnailFromImageIfAbsent:true,
                                 kCGImageSourceCreateThumbnailWithTransform:true,
                                 kCGImageSourceShouldCacheImmediately:true,
                                 kCGImageSourceThumbnailMaxPixelSize:min(maxEdge,max(meta.width,meta.height))]
        guard let image=CGImageSourceCreateThumbnailAtIndex(src,0,opts as CFDictionary) else {
            throw DevelopError.decode
        }
        return try encode(CIImage(cgImage:image),quality:84)
    }

    private func load(_ url:URL,maxEdge:Int) throws -> Source {
        let (src,meta)=try input(url)
        let size=try meta.scaled(maxEdge)
        let frame:CIImage
        var temperature:Float=5500
        if meta.isRaw {
            // RAWFilter automatically applies EXIF orientation. Check the decoder version
            // explicitly; no path here substitutes the camera's embedded preview.
            guard let raw=CIFilter(imageURL:url,options:nil),
                  raw.value(forKey:CIRAWFilterOption.decoderVersion.rawValue) != nil else {
                throw DevelopError.raw
            }
            let scale=max(size.width,size.height)/CGFloat(max(meta.width,meta.height))
            if scale<1 {
                raw.setValue(max(0.125,scale),forKey:CIRAWFilterOption.scaleFactor.rawValue)
            }
            if let k=raw.value(forKey:CIRAWFilterOption.neutralTemperature.rawValue) as? NSNumber,
               (1800...18000).contains(k.floatValue) {
                temperature=k.floatValue
            }
            guard let output=raw.outputImage else { throw DevelopError.raw }
            frame=output
        } else {
            guard let pixels=CGImageSourceCreateImageAtIndex(src,0,[kCGImageSourceShouldCache:false] as CFDictionary) else {
                throw DevelopError.decode
            }
            let props=CGImageSourceCopyPropertiesAtIndex(src,0,nil) as? [String:Any]
            let exif=props?[kCGImagePropertyOrientation as String] as? Int32 ?? 1
            let raster=CIImage(cgImage:pixels).oriented(forExifOrientation:exif)
            frame=raster.composited(over:CIImage(color:.white).cropped(to:raster.extent))
        }
        let rect=frame.extent
        guard !rect.isInfinite,rect.width>0,rect.height>0 else {throw DevelopError.decode}
        let x=size.width/rect.width, y=size.height/rect.height
        var image=frame.transformed(by:CGAffineTransform(translationX:-rect.minX,y:-rect.minY))
        if x != 1 || y != 1 {
            image=image.clampedToExtent().applyingFilter("CILanczosScaleTransform",parameters:[
                kCIInputScaleKey:y, kCIInputAspectRatioKey:x/y])
        }
        return Source(dimensions:meta,frame:image.cropped(to:CGRect(origin:.zero,size:size)),temperature:temperature)
    }

    private func encode(_ image:CIImage,quality:Int) throws -> Data {
        let key=CIImageRepresentationOption(rawValue:kCGImageDestinationLossyCompressionQuality as String)
        guard let data=context.jpegRepresentation(of:image,colorSpace:Self.output,
                                                   options:[key:Double(quality)/100]) else {
            throw DevelopError.encode
        }
        return data
    }

    private func grade(_ src:Source,_ settings:[String:String]) throws -> CIImage {
        let look=try FilmLook(settings,neutral:src.temperature)
        return look.render(src.frame)
    }

    func preview(_ url:URL,settings:[String:String],maxEdge:Int=1600) throws -> DevelopPreview {
        let attrs=try? url.resourceValues(forKeys:[.contentModificationDateKey,.fileSizeKey])
        let key=PreviewKey(url:url,edge:maxEdge,modified:attrs?.contentModificationDate,length:attrs?.fileSize)
        if cache?.key != key {
            cache=nil
            let src=try load(url,maxEdge:maxEdge)
            guard let pixels=context.createCGImage(src.frame,from:src.frame.extent,format:.RGBAh,colorSpace:Self.linear) else {
                throw src.dimensions.isRaw ? DevelopError.raw:.decode
            }
            let neutral=Source(dimensions:src.dimensions,frame:CIImage(cgImage:pixels),temperature:src.temperature)
            cache=(key,neutral,try encode(neutral.frame,quality:94))
        }
        guard let cached=cache else {throw DevelopError.decode}
        let result=try encode(grade(cached.source,settings),quality:94)
        return DevelopPreview(original:cached.original,processed:result,width:cached.source.dimensions.width,
                              height:cached.source.dimensions.height)
    }

    func jpeg(_ url:URL,settings:[String:String],maxEdge:Int,quality:Int) throws -> Data {
        guard (1...100).contains(quality) else {throw DevelopError.quality}
        let src=try load(url,maxEdge:maxEdge)
        return try encode(grade(src,settings),quality:quality)
    }
}

/// Independent visual approximations in display-referred sRGB. These are not Fujifilm
/// profiles. A single frame cannot recover infrared wavelengths, apply interframe NR,
/// or reproduce the capture settings (exposure, ISO, flash and multiple exposures).
private struct FilmLook {
    typealias RGB=SIMD3<Float>
    private enum Palette { case normal, classic, vivid, negative, nostalgic, reala, bleach }
    private let palette:Palette
    private let saturation, contrast, toe, shadow, highlight, chrome, blueChrome, range:Float
    private let gains, lift, luma:RGB
    private let mono:Bool
    private let toning:RGB
    private let grain, sharpness, denoise, clarity:Float
    private let grainSize:CGFloat
    private let localRange:Float

    init(_ settings:[String:String], neutral:Float) throws {
        func number(_ key:String)->Float {
            guard let s=settings[key],let x=Float(s),x.isFinite else {return 0}
            return max(-9,min(9,x))
        }
        let simulation=settings["filmSimulation"] ?? ""
        var baseSat:Float=1, slope:Float=1, floor:Float=0
        var tint=RGB.zero, weights=RGB(0.24,0.66,0.10)
        var gray=false, warmth:Float=0
        var style=Palette.normal
        switch simulation {
        case "Classic Chrome":
            style = .classic
            baseSat=0.80; slope=1.10; floor=0.022; tint=RGB(-0.011,0.006,0.020)
        case "Classic Neg.":
            style = .negative
            baseSat=0.87; slope=1.22; floor=0.012
        case "Nostalgic Neg.":
            style = .nostalgic
            baseSat=0.98; slope=1.055; floor=0.026
        case "Reala Ace":
            style = .reala
            baseSat=0.985; slope=1.085; floor=0.006
        case "Provia":
            baseSat=1.025; slope=1.025
        case "Velvia":
            style = .vivid
            baseSat=1.31; slope=1.18; tint=RGB(0,0.006,-0.009)
        case "Forte Chrome":
            style = .vivid
            baseSat=1.39; slope=1.235; tint=RGB(0.014,0.001,-0.006)
        case "Astia":
            baseSat=1.08; slope=0.97; floor=0.009; tint=RGB(0.017,0.002,-0.008)
        case "PRO Neg. Hi":
            baseSat=0.96; slope=1.09; tint=RGB(0.008,-0.003,-0.003)
        case "PRO Neg. Std":
            baseSat=0.90; slope=0.94; floor=0.015; tint=RGB(0.009,0.003,-0.006)
        case "Eterna":
            baseSat=0.70; slope=0.86; floor=0.037; tint=RGB(-0.009,0.004,0.009)
        case "Eterna Bleach Bypass":
            style = .bleach
            baseSat=0.50; slope=1.28; floor=0.007; tint=RGB(-0.009,0.005,0.008)
        case "Acros","Acros+R","Acros+G","Acros+Ye","Monochrome","Monochrome+G","Monochrome+R","Monochrome+Ye","Sepia":
            gray=true
            if simulation.hasPrefix("Acros") { slope=1.145;floor=0.008;weights=RGB(0.30,0.59,0.11) }
            if simulation.hasSuffix("+R"){weights=RGB(0.57,0.39,0.04)}
            if simulation.hasSuffix("+G"){weights=RGB(0.13,0.79,0.08)}
            if simulation.hasSuffix("+Ye"){weights=RGB(0.38,0.57,0.05)}
            warmth=simulation=="Sepia" ? 0.155 : number("monochromaticColor")*0.014
        default: throw DevelopError.simulation
        }
        mono=gray
        palette=style
        toning=RGB(0.67,0.08,-0.88)*warmth + RGB(0.65,-0.34,0.65)*(number("monochromaticMG")*0.014)
        luma=weights
        saturation=baseSat*(1+number("color")*0.079)
        contrast=slope; toe=floor; lift=tint
        shadow=number("shadow")*0.033
        highlight=number("highlight")*0.029
        switch settings["dynamicRangePriority"] {
        case "Strong":range=0.165
        case "Weak":range=0.095
        case "Auto":range=0.115
        default:
            switch settings["dynamicRange"] {
            case "DR200":range=0.045
            case "DR400":range=0.084
            case "DR-Auto":range=0.020
            default:range=0
            }
        }
        localRange=settings["areaOptimalDRNight"]=="On" ? 0.36 : (settings["areaOptimalDR"]=="On" ? 0.22 : 0)
        func strength(_ key:String)->Float {
            switch settings[key] {case "Strong":return 1;case "Weak":return 0.52;default:return 0}
        }
        chrome=strength("colorChrome")
        blueChrome=strength("colorChromeBlue")
        grain=strength("grain")
        grainSize=settings["grainSize"]=="Large" ? 1.85:1
        sharpness=number("sharpness")
        denoise=number("noiseReduction")
        clarity=number("clarity")
        // Mired offsets approximate the change from the as-shot neutral. For rendered
        // input the initial estimate is 5500 K and any existing WB is already baked in.
        let wb=settings["whiteBalance"] ?? ""
        var target=neutral, magenta:Float=0
        switch wb {
        // The two AWB preferences differ most under artificial lighting. Retain
        // more of its color in ambience mode and slightly neutralize it in white mode.
        case "Auto Ambience Priority":target=neutral+(5500-neutral)*0.35
        case "Auto White Priority":target=max(2000,neutral+(neutral-5500)*0.12)
        case "Daylight":target=5300
        case "Shade":target=7600
        case "Incandescent":target=2950
        case "Underwater":target=7700;magenta=0.049
        case "Fluorescent 1":target=6400;magenta=0.029
        case "Fluorescent 2":target=4850;magenta=0.042
        case "Fluorescent 3":target=3900;magenta=0.034
        default:
            if wb.hasSuffix("K"),let kelvin=Float(wb.dropLast()),(2000...12000).contains(kelvin){target=kelvin}
        }
        let warmthDelta=max(-0.30,min(0.30,(1/neutral-1/target)*1250))
        let red=warmthDelta+0.023*number("wbRed")
        let blue = -warmthDelta*1.17+0.024*number("wbBlue")
        let shift=RGB(red+magenta, -magenta, blue+magenta)
        let density:Float=(shift.x*0.24 + shift.y*0.66 + shift.z*0.10)*0.7
        gains=RGB(repeating:1)+shift-RGB(repeating:density)
    }

    private func map(_ sample:RGB)->RGB {
        let c=sample*gains
        let y=max(0,min(1,c.x*luma.x+c.y*luma.y+c.z*luma.z))
        let mid:Float=4*y*(1-y)
        let darkness:Float=1-y
        // A soft S with separate shoulders for highlight, shadow and dynamic range.
        var level:Float=y+(contrast-1)*(y-0.5)*mid
        level += toe*darkness*darkness
        level += (highlight*y*y-shadow*darkness*darkness)*mid*1.52
        level += range*mid*(0.35-y)
        var pixel=RGB(repeating:level)
        if mono {
            pixel += toning*mid
        } else {
            let chroma=c-RGB(repeating:y)
            let vividness=max(c.x,c.y,c.z)-min(c.x,c.y,c.z)
            pixel += chroma*saturation
            pixel += lift*min(1,mid+0.9*darkness*darkness)
            switch palette {
            case .classic:
                // Classic Chrome favors red over green and bends deep blues toward cyan.
                pixel.y += max(0,chroma.z)*0.11
                pixel.x += max(0,chroma.y)*0.08
                pixel.z -= max(0,chroma.x)*0.09
            case .vivid:
                pixel.y += max(0,chroma.y)*0.065
                pixel.z += max(0,chroma.z)*0.04
            case .negative:
                // Cool green shadows and warmer highlights, fading at either endpoint.
                pixel += RGB(-0.042,0.026,0.016)*(mid*darkness)
                pixel += RGB(0.044,-0.012,-0.023)*(mid*y)
                pixel.z += max(0,chroma.y)*0.12
            case .nostalgic:
                pixel += RGB(0.071,0.013,-0.074)*(mid*y)
                pixel += chroma*(0.12*darkness)
            case .reala:
                pixel -= chroma*(0.09*y*y)
                pixel.y += max(0,chroma.z)*0.04
            case .bleach:
                pixel -= chroma*(0.17*darkness*darkness)
            case .normal:break
            }
            // Deepen highly saturated colors while leaving neutral patches unaffected.
            pixel *= 1-chrome*0.16*vividness*vividness
            let blueExcess=max(0,c.z-0.45*c.x-0.55*c.y)
            pixel *= 1-blueChrome*0.25*blueExcess
        }
        return RGB(min(1,max(0,pixel.x)),min(1,max(0,pixel.y)),min(1,max(0,pixel.z)))
    }

    private func cube(_ side:Int)->Data {
        var samples=[SIMD4<Float>]()
        samples.reserveCapacity(side*side*side)
        for b in 0..<side {
            for g in 0..<side {
                for r in 0..<side {
                    let mapped=map(RGB(Float(r),Float(g),Float(b))/Float(side-1))
                    samples.append(SIMD4<Float>(mapped,1))
                }
            }
        }
        return samples.withUnsafeBytes{Data($0)}
    }

    // Fixed single-channel grain keeps repeated renders at a given size reproducible.
    private static let texture:CIImage = {
        let size=384
        var pixels=[UInt8]()
        pixels.reserveCapacity(size*size*4)
        var seed:UInt32=8031
        for _ in 0..<(size*size) {
            seed = seed &* 1664525 &+ 1013904223
            let n=UInt8(((seed>>24) + ((seed>>16)&255))/2)
            pixels.append(contentsOf:[n,n,n,255])
        }
        return CIImage(bitmapData:Data(pixels),bytesPerRow:size*4,size:CGSize(width:size,height:size),
                       format:.RGBA8,colorSpace:nil)
    }()

    func render(_ input:CIImage) -> CIImage {
        let rect=input.extent
        let scale=max(0.6,min(2.5,max(rect.width,rect.height)/3100))
        var image=input.clampedToExtent()
        if denoise > -4 {
            image=image.applyingFilter("CINoiseReduction",parameters:[
                "inputNoiseLevel":(denoise+4)*0.0035,"inputSharpness":0.15])
        }
        if localRange>0 {
            image=image.applyingFilter("CIHighlightShadowAdjust",parameters:[
                "inputShadowAmount":localRange,"inputHighlightAmount":1-localRange])
        }
        if sharpness>0 {
            image=image.applyingFilter("CIUnsharpMask",parameters:[
                kCIInputRadiusKey:scale,kCIInputIntensityKey:sharpness*0.22])
        } else if sharpness<0 {
            image=image.applyingFilter("CIGaussianBlur",parameters:[kCIInputRadiusKey:CGFloat(-sharpness)*0.18*scale])
        }
        let dimension=33
        image=image.cropped(to:rect).applyingFilter("CILinearToSRGBToneCurve")
        // Broader than sharpening. Blend only a fraction of the blurred layer for
        // negative clarity so fine detail survives. Clamp to avoid edge halos.
        if clarity != 0 {
            let extended=image.clampedToExtent()
            let radius:CGFloat=12*scale
            if clarity>0 {
                image=extended.applyingFilter("CIUnsharpMask",parameters:[
                    kCIInputRadiusKey:radius,kCIInputIntensityKey:clarity*0.095]).cropped(to:rect)
            } else {
                let soft=extended.applyingFilter("CIGaussianBlur",parameters:[kCIInputRadiusKey:radius]).cropped(to:rect)
                image=image.applyingFilter("CIDissolveTransition",parameters:[
                    kCIInputTargetImageKey:soft,kCIInputTimeKey:-clarity*0.058]).cropped(to:rect)
            }
        }
        image=image.applyingFilter("CIColorCube",parameters:["inputCubeDimension":dimension,"inputCubeData":cube(dimension)])
        if grain>0 {
            let amount=CGFloat(grain)*0.175
            let bias=(1-amount)*0.5
            let textureScale=max(1,scale)*grainSize
            let layer=Self.texture.applyingFilter("CIAffineTile")
                .transformed(by:CGAffineTransform(scaleX:textureScale,y:textureScale))
                .cropped(to:rect).applyingFilter("CIColorMatrix",parameters:[
                "inputRVector":CIVector(x:amount,y:0,z:0,w:0),"inputGVector":CIVector(x:0,y:amount,z:0,w:0),
                "inputBVector":CIVector(x:0,y:0,z:amount,w:0),"inputBiasVector":CIVector(x:bias,y:bias,z:bias,w:0)])
            image=layer.applyingFilter("CIOverlayBlendMode",parameters:[kCIInputBackgroundImageKey:image])
        }
        return image.applyingFilter("CISRGBToneCurveToLinear").cropped(to:rect)
    }
}
