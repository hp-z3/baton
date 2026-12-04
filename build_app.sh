#!/bin/bash
# Build Baton.app (SwiftPM + manual bundle, no Xcode required).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
OUT="$ROOT/build/Baton.app"
VERSION="$(cd "$ROOT" && python3 -c 'from engine.version import VERSION; print(VERSION)')"
(cd "$ROOT/app" && swift build -c release)
BIN="$(cd "$ROOT/app" && swift build -c release --show-bin-path)/Baton"
rm -rf "$OUT"; mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
cp "$BIN" "$OUT/Contents/MacOS/Baton"
rsync -a --exclude '__pycache__' --exclude 'tests' "$ROOT/engine" "$OUT/Contents/Resources/"
cp "$ROOT/app/Resources/AppIcon.icns" "$OUT/Contents/Resources/AppIcon.icns"
rsync -a --exclude '.DS_Store' "$ROOT/app/Web/" "$OUT/Contents/Resources/Web/"
cat > "$OUT/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Baton</string>
<key>CFBundleDisplayName</key><string>Baton</string>
<key>CFBundleIdentifier</key><string>local.baton.app</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundleExecutable</key><string>Baton</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$VERSION</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PL
codesign --force --deep -s - "$OUT" 2>&1 | tail -1 || true
echo "built: $OUT"
