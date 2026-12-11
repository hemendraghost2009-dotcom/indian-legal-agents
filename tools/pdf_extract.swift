import Foundation
import PDFKit
import Vision
import AppKit

struct PageResult: Codable {
    let page: Int
    let method: String
    let text: String
}

struct ExtractOutput: Codable {
    let file: String
    let pageCount: Int
    let pages: [PageResult]
}

func recognizeText(from cgImage: CGImage) -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["en-US", "hi-IN"]

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([request])
        guard let observations = request.results else { return "" }
        let lines = observations.compactMap { $0.topCandidates(1).first?.string }
        return lines.joined(separator: "\n")
    } catch {
        return ""
    }
}

func renderPDFPageToCGImage(_ page: PDFPage, scale: CGFloat = 2.0) -> CGImage? {
    let bounds = page.bounds(for: .mediaBox)
    let width = max(1, Int(bounds.width * scale))
    let height = max(1, Int(bounds.height * scale))
    let colorSpace = CGColorSpaceCreateDeviceRGB()
    guard let context = CGContext(
        data: nil,
        width: width,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: 0,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else {
        return nil
    }
    context.setFillColor(CGColor.white)
    context.fill(CGRect(x: 0, y: 0, width: width, height: height))
    context.scaleBy(x: scale, y: scale)
    context.translateBy(x: -bounds.origin.x, y: -bounds.origin.y)
    page.draw(with: .mediaBox, to: context)
    return context.makeImage()
}

func nonWhitespaceCount(_ s: String) -> Int {
    return s.unicodeScalars.filter { !CharacterSet.whitespacesAndNewlines.contains($0) }.count
}

func hasGarbledChars(_ s: String) -> Bool {
    return s.unicodeScalars.contains { $0.value == 0 || ($0.value < 32 && $0 != "\n" && $0 != "\r" && $0 != "\t") }
}

func processFile(path: String, forceOCR: Bool) -> ExtractOutput {
    let url = URL(fileURLWithPath: path)
    let ext = url.pathExtension.lowercased()

    if ext == "pdf" {
        guard let doc = PDFDocument(url: url) else {
            return ExtractOutput(file: path, pageCount: 0, pages: [])
        }
        var results: [PageResult] = []
        for i in 0..<doc.pageCount {
            guard let page = doc.page(at: i) else { continue }
            let rawEmbedded = (page.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let embedded = rawEmbedded.replacingOccurrences(of: "\u{0000}", with: "")
            let needsOCR = forceOCR || nonWhitespaceCount(embedded) < 25 || hasGarbledChars(rawEmbedded)
            if !needsOCR {
                results.append(PageResult(page: i + 1, method: "text", text: embedded))
            } else if let img = renderPDFPageToCGImage(page, scale: 2.2) {
                let ocr = recognizeText(from: img)
                if forceOCR || nonWhitespaceCount(ocr) >= nonWhitespaceCount(embedded) || hasGarbledChars(rawEmbedded) {
                    results.append(PageResult(page: i + 1, method: "ocr", text: ocr.isEmpty ? embedded : ocr))
                } else {
                    results.append(PageResult(page: i + 1, method: "text", text: embedded))
                }
            } else {
                results.append(PageResult(page: i + 1, method: "text", text: embedded))
            }
        }
        return ExtractOutput(file: path, pageCount: doc.pageCount, pages: results)
    } else {
        if let nsImage = NSImage(contentsOf: url),
           let cgImage = nsImage.cgImage(forProposedRect: nil, context: nil, hints: nil) {
            let ocr = recognizeText(from: cgImage)
            return ExtractOutput(
                file: path,
                pageCount: 1,
                pages: [PageResult(page: 1, method: "ocr", text: ocr)]
            )
        }
        return ExtractOutput(file: path, pageCount: 0, pages: [])
    }
}

let args = CommandLine.arguments
if args.count < 2 {
    fputs("Usage: pdf_extract <file_path> [--ocr]\n", stderr)
    exit(1)
}
let filePath = args[1]
let forceOCR = args.contains("--ocr")
let output = processFile(path: filePath, forceOCR: forceOCR)
let encoder = JSONEncoder()
encoder.outputFormatting = [.prettyPrinted, .withoutEscapingSlashes]
if let data = try? encoder.encode(output), let json = String(data: data, encoding: .utf8) {
    print(json)
} else {
    exit(2)
}
