// Copyright 2026 UtterBench Contributors
// Licensed under the Apache License, Version 2.0.
//
// Minimal stdio probe for macOS SpeechAnalyzer / SpeechTranscriber (macOS 26+)
// and Apple Silicon physical memory footprint (`phys_footprint`) reporting.

import Darwin
import Foundation

struct ProbeMetaEvent: Codable {
    let kind: String
    let text: String
    let audio_cursor_ms: Int
    let phys_footprint_mb: Double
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

let args = CommandLine.arguments
if args.contains("--footprint-only") {
    let event = ProbeMetaEvent(
        kind: "meta",
        text: "apple-speech-probe-ready",
        audio_cursor_ms: 0,
        phys_footprint_mb: currentPhysFootprintMB()
    )
    if let data = try? JSONEncoder().encode(event),
       let json = String(data: data, encoding: .utf8) {
        print(json)
    }
    exit(0)
}

fputs(
    "apple-speech-probe: wire macOS 26 SpeechAnalyzer/SpeechTranscriber AsyncSequence stream in Day 4.\n",
    stderr
)
exit(0)
