// swift-tools-version:5.9
import PackageDescription
let package = Package(
    name: "Baton",
    platforms: [.macOS(.v13)],
    targets: [.executableTarget(name: "Baton", path: "Sources/Baton",
                                linkerSettings: [.linkedFramework("WebKit"), .linkedFramework("AppKit")])]
)
