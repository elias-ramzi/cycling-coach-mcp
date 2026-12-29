// QR code for the LAN token URL, so a phone joins by pointing its camera
// rather than by typing a token. CoreImage's own generator: no dependency,
// nothing leaves the machine.

import AppKit
import CoreImage

func qrCodeImage(for text: String, scale: CGFloat = 8) -> NSImage? {
    guard let data = text.data(using: .utf8),
          let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
    filter.setValue(data, forKey: "inputMessage")
    // Medium correction: the URL is long, and a denser code scans worse on a
    // phone screen at arm's length.
    filter.setValue("M", forKey: "inputCorrectionLevel")
    guard let output = filter.outputImage else { return nil }
    let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
    let rep = NSCIImageRep(ciImage: scaled)
    let image = NSImage(size: rep.size)
    image.addRepresentation(rep)
    return image
}
