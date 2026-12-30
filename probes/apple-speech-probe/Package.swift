// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "apple-speech-probe",
    platforms: [.macOS(.v15)],
    products: [
        .executable(name: "apple-speech-probe", targets: ["apple-speech-probe"])
    ],
    targets: [
        .executableTarget(
            name: "apple-speech-probe",
            swiftSettings: [
                .swiftLanguageMode(.v5)
            ]
        )
    ]
)
