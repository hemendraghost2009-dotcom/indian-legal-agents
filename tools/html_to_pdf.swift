import Foundation
import AppKit
import PDFKit

let args = CommandLine.arguments
if args.count < 3 {
    fputs("Usage: html_to_pdf <input.html> <output.pdf>\n", stderr)
    exit(1)
}

let inputURL = URL(fileURLWithPath: args[1])
let outputURL = URL(fileURLWithPath: args[2])

guard let htmlData = try? Data(contentsOf: inputURL),
      let attrStr = try? NSAttributedString(
          data: htmlData,
          options: [
              .documentType: NSAttributedString.DocumentType.html,
              .characterEncoding: String.Encoding.utf8.rawValue
          ],
          documentAttributes: nil
      ) else {
    fputs("Failed to load HTML\n", stderr)
    exit(2)
}

let pageSize = CGSize(width: 595.28, height: 841.89) // A4 in points
let marginLeft: CGFloat = 56.0
let marginRight: CGFloat = 46.0
let marginTop: CGFloat = 54.0
let marginBottom: CGFloat = 54.0
let textRect = CGRect(
    x: marginLeft,
    y: marginBottom,
    width: pageSize.width - marginLeft - marginRight,
    height: pageSize.height - marginTop - marginBottom
)

let framesetter = CTFramesetterCreateWithAttributedString(attrStr as CFAttributedString)
let pdfData = NSMutableData()
var mediaBox = CGRect(origin: .zero, size: pageSize)

guard let consumer = CGDataConsumer(data: pdfData as CFMutableData),
      let context = CGContext(consumer: consumer, mediaBox: &mediaBox, nil) else {
    fputs("Failed to create PDF context\n", stderr)
    exit(3)
}

var currentIndex = 0
let totalLength = attrStr.length

while currentIndex < totalLength {
    context.beginPDFPage(nil)
    let path = CGMutablePath()
    path.addRect(textRect)
    let frame = CTFramesetterCreateFrame(framesetter, CFRange(location: currentIndex, length: 0), path, nil)
    CTFrameDraw(frame, context)
    let visibleRange = CTFrameGetVisibleStringRange(frame)
    context.endPDFPage()
    if visibleRange.length <= 0 {
        break
    }
    currentIndex += visibleRange.length
}

context.closePDF()

do {
    try pdfData.write(to: outputURL, options: .atomic)
} catch {
    fputs("Failed to write PDF: \(error)\n", stderr)
    exit(4)
}
