//
//  make_icon.swift — generate the Cuisine app icons without external tools.
//
//  Run:  swift scripts/make_icon.swift        (from ios/, or anywhere)
//
//  The logo is Icon/logo.svg — the elias-ramzi.github.io drawing with its
//  color left as currentColor. For each appearance (light, dark) this script:
//    1. injects the variant's color into the SVG and rasterizes it at
//       1024 pt with Quick Look (qlmanage, built into macOS),
//    2. keys the raster's white surround out (Quick Look flattens SVG
//       transparency onto white) by un-blending each pixel against the logo
//       color, leaving a clean alpha mask,
//    3. composites the logo centered on a full-bleed 1024×1024 square with a
//       subtle radial-gradient background — no rounded corners, no text (the
//       system applies the icon mask),
//    4. writes the PNGs into the AppIcon appiconset.
//
//  Every radial gradient uses startRadius: 0 with .drawsBeforeStartLocation
//  so no hole appears at the gradient's center.
//

import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let scriptsDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
let iosDir = scriptsDir.deletingLastPathComponent()
let svgSource = iosDir.appendingPathComponent("Icon/logo.svg")
let appIconSet = iosDir.appendingPathComponent("Cuisine/Assets.xcassets/AppIcon.appiconset")

let size = 1024
let logoScale = 0.62

struct Variant {
    let name: String
    let logoHex: String        // injected into the SVG in place of currentColor
    let bgCenter: CGColor
    let bgEdge: CGColor
    let outputName: String
}

let variants = [
    Variant(
        name: "light",
        logoHex: "#1b589e",    // the site's accent
        bgCenter: CGColor(red: 1, green: 1, blue: 1, alpha: 1),
        bgEdge: CGColor(red: 0.91, green: 0.94, blue: 0.97, alpha: 1),
        outputName: "icon-1024.png"
    ),
    Variant(
        name: "dark",
        logoHex: "#87c6f2",    // the site's dark-mode accent
        bgCenter: CGColor(red: 0.086, green: 0.188, blue: 0.302, alpha: 1),
        bgEdge: CGColor(red: 0.043, green: 0.086, blue: 0.149, alpha: 1),
        outputName: "icon-1024-dark.png"
    ),
]

// MARK: Helpers

func hexColor(_ hex: String) -> (r: UInt8, g: UInt8, b: UInt8) {
    let v = hex.dropFirst()
    return (
        UInt8(v.dropFirst(0).prefix(2), radix: 16)!,
        UInt8(v.dropFirst(2).prefix(2), radix: 16)!,
        UInt8(v.dropFirst(4).prefix(2), radix: 16)!
    )
}

func rasterize(svgText: String, into dir: URL, named base: String) throws -> CGImage {
    let svgURL = dir.appendingPathComponent("\(base).svg")
    try svgText.write(to: svgURL, atomically: true, encoding: .utf8)
    let ql = Process()
    ql.executableURL = URL(fileURLWithPath: "/usr/bin/qlmanage")
    ql.arguments = ["-t", "-s", "\(size)", "-o", dir.path, svgURL.path]
    try ql.run()
    ql.waitUntilExit()
    guard ql.terminationStatus == 0 else {
        throw NSError(domain: "make_icon", code: 1,
                      userInfo: [NSLocalizedDescriptionKey: "qlmanage failed for \(base)"])
    }
    let png = dir.appendingPathComponent("\(base).svg.png")
    guard let source = CGImageSourceCreateWithURL(png as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        throw NSError(domain: "make_icon", code: 2,
                      userInfo: [NSLocalizedDescriptionKey: "no image at \(png.path)"])
    }
    return image
}

/// Turn a logo-on-white raster into a tinted RGBA image with the white keyed
/// out. Each flattened pixel is logoColor·a + white·(1−a); solving for the
/// coverage a on the channel where the logo differs most from white gives a
/// clean alpha, including anti-aliased edges.
func keyedLogo(_ raster: CGImage, logo: (r: UInt8, g: UInt8, b: UInt8)) -> CGImage? {
    guard let ctx = CGContext(
        data: nil, width: raster.width, height: raster.height, bitsPerComponent: 8,
        bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ), let data = ctx.data else { return nil }

    ctx.draw(raster, in: CGRect(x: 0, y: 0, width: raster.width, height: raster.height))

    let channels = [logo.r, logo.g, logo.b]
    // The channel with the largest distance from white carries the most signal.
    let ch = channels.indices.max(by: { abs(255 - Int(channels[$0])) < abs(255 - Int(channels[$1])) })!
    let denom = max(1, 255 - Int(channels[ch]))

    let width = raster.width, height = raster.height, bytesPerRow = ctx.bytesPerRow
    let bytes = data.bindMemory(to: UInt8.self, capacity: bytesPerRow * height)
    for y in 0..<height {
        for x in 0..<width {
            let i = y * bytesPerRow + x * 4
            let pixel = [bytes[i], bytes[i + 1], bytes[i + 2]]  // R, G, B
            let a = min(255, max(0, (255 - Int(pixel[ch])) * 255 / denom))
            let alpha = UInt8(a)
            // Premultiplied output in the logo color.
            bytes[i] = UInt8((Int(logo.r) * a) / 255)
            bytes[i + 1] = UInt8((Int(logo.g) * a) / 255)
            bytes[i + 2] = UInt8((Int(logo.b) * a) / 255)
            bytes[i + 3] = alpha
        }
    }
    return ctx.makeImage()
}

func composite(logo: CGImage, variant: Variant, to output: URL) throws {
    guard let context = CGContext(
        data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
        space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else { throw NSError(domain: "make_icon", code: 3) }
    context.interpolationQuality = .high

    guard let gradient = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [variant.bgCenter, variant.bgEdge] as CFArray,
        locations: [0, 1]
    ) else { throw NSError(domain: "make_icon", code: 4) }
    let mid = CGPoint(x: size / 2, y: size / 2)
    context.drawRadialGradient(
        gradient,
        startCenter: mid, startRadius: 0,
        endCenter: mid, endRadius: CGFloat(size) * 0.9,
        options: [.drawsBeforeStartLocation, .drawsAfterEndLocation]
    )

    let side = CGFloat(size) * logoScale
    let rect = CGRect(x: (CGFloat(size) - side) / 2, y: (CGFloat(size) - side) / 2,
                      width: side, height: side)
    context.draw(logo, in: rect)

    guard let image = context.makeImage(),
          let destination = CGImageDestinationCreateWithURL(
              output as CFURL, UTType.png.identifier as CFString, 1, nil) else {
        throw NSError(domain: "make_icon", code: 5)
    }
    CGImageDestinationAddImage(destination, image, nil)
    guard CGImageDestinationFinalize(destination) else {
        throw NSError(domain: "make_icon", code: 6)
    }
    print("wrote \(output.lastPathComponent) (\(variant.name))")
}

// MARK: Run

let svgText = try String(contentsOf: svgSource, encoding: .utf8)
let tempDir = FileManager.default.temporaryDirectory
    .appendingPathComponent("cuisine-icon-\(UUID().uuidString)")
try FileManager.default.createDirectory(at: tempDir, withIntermediateDirectories: true)
defer { try? FileManager.default.removeItem(at: tempDir) }

for variant in variants {
    let colored = svgText.replacingOccurrences(of: "currentColor", with: variant.logoHex)
    let raster = try rasterize(svgText: colored, into: tempDir, named: "logo-\(variant.name)")
    guard let logo = keyedLogo(raster, logo: hexColor(variant.logoHex)) else {
        throw NSError(domain: "make_icon", code: 7)
    }
    try composite(logo: logo, variant: variant,
                  to: appIconSet.appendingPathComponent(variant.outputName))
}
