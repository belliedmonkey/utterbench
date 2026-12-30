// Copyright 2026 UtterBench Contributors
// Licensed under the Apache License, Version 2.0.
//
// Native macOS 26+ SpeechAnalyzer / SpeechTranscriber streaming probe.
// Streams either a WAV audio file (`--wav <path>`) or raw 16 kHz mono PCM16LE
// chunks from stdin (`--stdin-pcm`), optionally injecting 30-term slide hotwords
// via `AnalysisContext.contextualStrings[.general]`, and emits UtterBench NDJSON
// events (`partial`, `final`, `eot`, `meta`) with Apple Silicon `phys_footprint_mb`.

import AVFoundation
import CoreMedia
import Darwin
import Foundation
import Speech

struct ProbeEvent: Codable {
    let kind: String
    let text: String
    let audio_cursor_ms: Int
    let phys_footprint_mb: Double?
    let elapsed_ms: Double?
}

func currentPhysFootprintMB() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size) / 4
    let result = withUnsafeMutablePointer(to: &info) { ptr -> kern_return_t in
        ptr.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { intPtr in
            task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), intPtr, &count)
        }
    }
    guard result == KERN_SUCCESS else { return 0.0 }
    return (Double(info.phys_footprint) / (1024.0 * 1024.0) * 100.0).rounded() / 100.0
}

func emit(_ event: ProbeEvent) {
    let encoder = JSONEncoder()
    if let data = try? encoder.encode(event),
       let line = String(data: data, encoding: .utf8) {
        print(line)
        fflush(stdout)
    }
}

struct ProbeOptions {
    var localeId: String = "en-US"
    var wavPath: String? = nil
    var stdinPCM: Bool = false
    var footprintOnly: Bool = false
    var listLocales: Bool = false
    var hotwords: [String] = []
    var chunkMs: Int = 100
    var realtime: Bool = false
}

func parseArgs(_ args: [String]) -> ProbeOptions {
    var opts = ProbeOptions()
    var i = 1
    while i < args.count {
        switch args[i] {
        case "--locale":
            if i + 1 < args.count { opts.localeId = args[i + 1]; i += 1 }
        case "--wav":
            if i + 1 < args.count { opts.wavPath = args[i + 1]; i += 1 }
        case "--stdin-pcm":
            opts.stdinPCM = true
        case "--footprint-only":
            opts.footprintOnly = true
        case "--list-locales":
            opts.listLocales = true
        case "--hotwords":
            if i + 1 < args.count {
                opts.hotwords = args[i + 1]
                    .split(separator: "|")
                    .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                    .filter { !$0.isEmpty }
                i += 1
            }
        case "--chunk-ms":
            if i + 1 < args.count, let v = Int(args[i + 1]), v > 0 { opts.chunkMs = v; i += 1 }
        case "--realtime":
            opts.realtime = true
        default:
            break
        }
        i += 1
    }
    return opts
}

@available(macOS 26.0, *)
func resolveLocale(_ raw: String) async -> Locale {
    let requested = Locale(identifier: raw)
    if let matched = await SpeechTranscriber.supportedLocale(equivalentTo: requested) {
        return matched
    }
    let fallback = Locale(identifier: "en_US")
    if let matched = await SpeechTranscriber.supportedLocale(equivalentTo: fallback) {
        return matched
    }
    return requested
}

@available(macOS 26.0, *)
func ensureInstalled(module: SpeechTranscriber) async throws {
    let status = await AssetInventory.status(forModules: [module])
    if status == .installed {
        return
    }
    if status == .supported || status == .downloading {
        if let req = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
            try await req.downloadAndInstall()
        }
    }
}

@available(macOS 26.0, *)
func makePCMBuffer(from pcm16: Data, sampleRate: Double) -> AVAudioPCMBuffer? {
    let frameCount = pcm16.count / 2
    guard frameCount > 0 else { return nil }
    guard let format = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: sampleRate,
        channels: 1,
        interleaved: true
    ) else { return nil }
    guard let buf = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frameCount)) else {
        return nil
    }
    buf.frameLength = AVAudioFrameCount(frameCount)
    pcm16.withUnsafeBytes { rawBuf in
        if let src = rawBuf.baseAddress, let dst = buf.int16ChannelData?[0] {
            memcpy(dst, src, frameCount * 2)
        }
    }
    return buf
}

@available(macOS 26.0, *)
func convertBuffer(_ input: AVAudioPCMBuffer, to targetFormat: AVAudioFormat) throws -> AVAudioPCMBuffer {
    if input.format == targetFormat {
        return input
    }
    guard let converter = AVAudioConverter(from: input.format, to: targetFormat) else {
        throw NSError(domain: "UtterBenchProbe", code: 1, userInfo: [NSLocalizedDescriptionKey: "Failed to build AVAudioConverter"])
    }
    let ratio = targetFormat.sampleRate / input.format.sampleRate
    let outFrames = AVAudioFrameCount(ceil(Double(input.frameLength) * ratio)) + 16
    guard let outBuf = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outFrames) else {
        throw NSError(domain: "UtterBenchProbe", code: 2, userInfo: [NSLocalizedDescriptionKey: "Failed to allocate output PCM buffer"])
    }
    var consumed = false
    var convError: NSError?
    converter.convert(to: outBuf, error: &convError) { _, outStatus in
        if consumed {
            outStatus.pointee = .noDataNow
            return nil
        }
        consumed = true
        outStatus.pointee = .haveData
        return input
    }
    if let err = convError {
        throw err
    }
    return outBuf
}

@available(macOS 26.0, *)
func runSpeechAnalyzer(opts: ProbeOptions) async throws {
    guard SpeechTranscriber.isAvailable else {
        fputs("apple-speech-probe: SpeechTranscriber is unavailable on this hardware.\n", stderr)
        exit(2)
    }

    if opts.listLocales {
        let installed = await SpeechTranscriber.installedLocales.map(\.identifier).sorted()
        let supported = await SpeechTranscriber.supportedLocales.map(\.identifier).sorted()
        let payload: [String: Any] = ["installed": installed, "supported": supported]
        if let data = try? JSONSerialization.data(withJSONObject: payload),
           let s = String(data: data, encoding: .utf8) {
            print(s)
        }
        return
    }

    let locale = await resolveLocale(opts.localeId)
    let transcriber = SpeechTranscriber(
        locale: locale,
        transcriptionOptions: [],
        reportingOptions: [.volatileResults, .fastResults],
        attributeOptions: [.audioTimeRange]
    )
    try await ensureInstalled(module: transcriber)

    let context = AnalysisContext()
    if !opts.hotwords.isEmpty {
        context.contextualStrings[.general] = opts.hotwords
    }

    let analyzer = SpeechAnalyzer(
        modules: [transcriber],
        options: SpeechAnalyzer.Options(priority: .userInitiated, modelRetention: .whileInUse)
    )
    try await analyzer.setContext(context)

    let tStart = DispatchTime.now().uptimeNanoseconds
    var peakFootprint = currentPhysFootprintMB()

    let readerTask = Task {
        var finalSegments: [String] = []
        var lastCursorMs = 0
        for try await result in transcriber.results {
            let text = String(result.text.characters).trimmingCharacters(in: .whitespacesAndNewlines)
            let endSec = CMTimeGetSeconds(CMTimeRangeGetEnd(result.range))
            let cursorMs = endSec.isFinite && endSec >= 0 ? Int(endSec * 1000.0) : lastCursorMs
            lastCursorMs = cursorMs
            let fp = currentPhysFootprintMB()
            if fp > peakFootprint { peakFootprint = fp }
            let elapsedMs = Double(DispatchTime.now().uptimeNanoseconds - tStart) / 1_000_000.0

            if result.isFinal {
                if !text.isEmpty { finalSegments.append(text) }
                emit(ProbeEvent(
                    kind: "final",
                    text: text,
                    audio_cursor_ms: cursorMs,
                    phys_footprint_mb: peakFootprint,
                    elapsed_ms: (elapsedMs * 100).rounded() / 100
                ))
            } else if !text.isEmpty {
                emit(ProbeEvent(
                    kind: "partial",
                    text: text,
                    audio_cursor_ms: cursorMs,
                    phys_footprint_mb: peakFootprint,
                    elapsed_ms: (elapsedMs * 100).rounded() / 100
                ))
            }
        }
        return (finalSegments, lastCursorMs)
    }

    if let wavPath = opts.wavPath {
        let url = URL(fileURLWithPath: wavPath)
        let audioFile = try AVAudioFile(forReading: url)
        guard let targetFormat = await SpeechAnalyzer.bestAvailableAudioFormat(
            compatibleWith: [transcriber],
            considering: audioFile.processingFormat
        ) else {
            throw NSError(domain: "UtterBenchProbe", code: 3, userInfo: [NSLocalizedDescriptionKey: "No compatible audio format"])
        }
        try await analyzer.prepareToAnalyze(in: targetFormat)

        let (inputSeq, continuation) = AsyncStream<AnalyzerInput>.makeStream()
        let feedTask = Task {
            let framesPerChunk = AVAudioFrameCount(max(Int(audioFile.processingFormat.sampleRate) * opts.chunkMs / 1000, 160))
            while audioFile.framePosition < audioFile.length {
                let remaining = AVAudioFrameCount(audioFile.length - audioFile.framePosition)
                let toRead = min(framesPerChunk, remaining)
                guard let buf = AVAudioPCMBuffer(pcmFormat: audioFile.processingFormat, frameCapacity: toRead) else { break }
                try audioFile.read(into: buf, frameCount: toRead)
                if buf.frameLength == 0 { break }
                let converted = try convertBuffer(buf, to: targetFormat)
                continuation.yield(AnalyzerInput(buffer: converted))
                if opts.realtime {
                    try await Task.sleep(nanoseconds: UInt64(opts.chunkMs) * 1_000_000)
                }
            }
            continuation.finish()
        }

        _ = try await analyzer.analyzeSequence(inputSeq)
        try await feedTask.value
        try await analyzer.finalizeAndFinishThroughEndOfInput()
    } else if opts.stdinPCM {
        guard let srcFormat = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: 16000,
            channels: 1,
            interleaved: true
        ),
        let targetFormat = await SpeechAnalyzer.bestAvailableAudioFormat(
            compatibleWith: [transcriber],
            considering: srcFormat
        ) else {
            throw NSError(domain: "UtterBenchProbe", code: 4, userInfo: [NSLocalizedDescriptionKey: "No compatible audio format for 16kHz PCM"])
        }
        try await analyzer.prepareToAnalyze(in: targetFormat)

        let (inputSeq, continuation) = AsyncStream<AnalyzerInput>.makeStream()
        let chunkBytes = max((16000 * 2 * opts.chunkMs) / 1000, 320)
        let feedTask = Task.detached {
            let stdin = FileHandle.standardInput
            while true {
                let data = stdin.readData(ofLength: chunkBytes)
                if data.isEmpty { break }
                if let pcmBuf = makePCMBuffer(from: data, sampleRate: 16000),
                   let converted = try? convertBuffer(pcmBuf, to: targetFormat) {
                    continuation.yield(AnalyzerInput(buffer: converted))
                }
            }
            continuation.finish()
        }

        _ = try await analyzer.analyzeSequence(inputSeq)
        await feedTask.value
        try await analyzer.finalizeAndFinishThroughEndOfInput()
    } else {
        fputs("Usage: apple-speech-probe [--wav <path> | --stdin-pcm | --footprint-only | --list-locales] [--locale en-US] [--hotwords 'A|B'] [--realtime]\n", stderr)
        exit(1)
    }

    let (_, lastCursorMs) = try await readerTask.value
    let totalElapsedMs = Double(DispatchTime.now().uptimeNanoseconds - tStart) / 1_000_000.0
    let finalFP = max(peakFootprint, currentPhysFootprintMB())
    emit(ProbeEvent(
        kind: "eot",
        text: "",
        audio_cursor_ms: lastCursorMs,
        phys_footprint_mb: finalFP,
        elapsed_ms: (totalElapsedMs * 100).rounded() / 100
    ))
    emit(ProbeEvent(
        kind: "meta",
        text: "locale=\(locale.identifier) hotwords=\(opts.hotwords.count)",
        audio_cursor_ms: lastCursorMs,
        phys_footprint_mb: finalFP,
        elapsed_ms: (totalElapsedMs * 100).rounded() / 100
    ))
}

let opts = parseArgs(CommandLine.arguments)
if opts.footprintOnly {
    emit(ProbeEvent(
        kind: "meta",
        text: "apple-speech-probe-ready",
        audio_cursor_ms: 0,
        phys_footprint_mb: currentPhysFootprintMB(),
        elapsed_ms: 0.0
    ))
    exit(0)
}

if #available(macOS 26.0, *) {
    let sema = DispatchSemaphore(value: 0)
    var exitCode: Int32 = 0
    Task {
        do {
            try await runSpeechAnalyzer(opts: opts)
        } catch {
            fputs("apple-speech-probe error: \(error)\n", stderr)
            exitCode = 1
        }
        sema.signal()
    }
    sema.wait()
    exit(exitCode)
} else {
    fputs("apple-speech-probe requires macOS 26.0+ for SpeechAnalyzer.\n", stderr)
    exit(2)
}
