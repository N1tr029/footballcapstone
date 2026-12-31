import Foundation
import Vision
import ImageIO

struct Input: Decodable {
    let png: String
    let scoreboard: Bool?
}
struct Caption: Encodable {
    let text: String
    let confidence: Float
    let x: Double, y: Double, width: Double, height: Double
}
struct Reading: Encodable {
    let number: Int; let confidence: Float
    let x: Double; let y: Double; let width: Double; let height: Double
}

let regex = try! NSRegularExpression(pattern: "(?<![A-Za-z0-9])[0-9IOlZ]{1,2}(?![A-Za-z0-9])")

func recognize(_ data: Data) -> Data {
    var captions: [Caption] = []
    var readings: [Reading] = []
    if let input = try? JSONDecoder().decode(Input.self, from: data),
       let png = Data(base64Encoded: input.png),
       let source = CGImageSourceCreateWithData(png as CFData, nil),
       let image = CGImageSourceCreateImageAtIndex(source, 0, nil) {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        request.recognitionLanguages = ["en-US"]
        request.usesCPUOnly = true
        if (try? VNImageRequestHandler(cgImage: image, options: [:]).perform([request])) != nil {
            for result in request.results ?? [] {
                for candidate in result.topCandidates(1) {
                    let original = candidate.string
                    if input.scoreboard == true {
                        let box = result.boundingBox
                        captions.append(Caption(text: original, confidence: candidate.confidence,
                            x: box.minX, y: 1 - box.maxY, width: box.width, height: box.height))
                        continue
                    }
                    for match in regex.matches(in: original, range: NSRange(original.startIndex..., in: original)) {
                        guard let range = Range(match.range, in: original) else { continue }
                        let token = String(original[range])
                        var text = token
                        guard token.contains(where: { $0.isNumber }) else { continue }
                        for (letter, digit) in [("I", "1"), ("l", "1"), ("O", "0"), ("Z", "2")] {
                            text = text.replacingOccurrences(of: letter, with: digit)
                        }
                        if text.count >= 1 && text.count <= 2 && text.allSatisfy({ $0.isNumber }),
                           let number = Int(text), candidate.confidence >= 0.65 {
                            let box = (try? candidate.boundingBox(for: range))?.boundingBox ?? result.boundingBox
                            readings.append(Reading(number: number, confidence: candidate.confidence,
                                x: box.minX, y: 1 - box.maxY, width: box.width, height: box.height))
                        }
                    }
                }
            }
        }
    }
    if !captions.isEmpty { return (try? JSONEncoder().encode(captions)) ?? Data("[]".utf8) }
    return (try? JSONEncoder().encode(readings)) ?? Data("[]".utf8)
}

let output = FileHandle.standardOutput
if CommandLine.arguments.dropFirst().first == "--stream" {
    // One request and one response per line. No Vision objects survive a crop.
    output.write(Data("jersey-ocr-v1\n".utf8))
    while let line = readLine() {
        autoreleasepool {
            var result = recognize(Data(line.utf8))
            result.append(10)
            output.write(result)
        }
    }
} else {
    // Retain the single-image interface used by packaged clients.
    output.write(recognize(FileHandle.standardInput.readDataToEndOfFile()))
}
