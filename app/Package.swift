// swift-tools-version:5.9
import PackageDescription
let package = Package(
    name: "AgentSync",
    platforms: [.macOS(.v13)],
    targets: [.executableTarget(name: "AgentSync", path: "Sources/AgentSync",
                                linkerSettings: [.linkedFramework("WebKit"), .linkedFramework("AppKit")])]
)
