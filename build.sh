#!/bin/bash
# Build the independent public app from local resources.
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# -gt 1 || ($# -eq 1 && "$1" != --public) ]]; then exit 2; fi
mkdir -p .build/modules .build/FilmShelf.iconset
stage=$(mktemp -d "$PWD/.build/assemble-XXXXXX")
product='FilmShelf.app'
identifier='io.github.sky163zy.FilmShelf'
output="$PWD/.build/public"
library="$stage/examples"
mkdir -p "$output"
python3 -I -S -B tools/public_library.py --output "$library"
set -- --public
swiftargs=(-module-cache-path "$PWD/.build/modules" -target arm64-apple-macos11)
swiftc "${swiftargs[@]}" tools/Icon.swift -o .build/Icon
.build/Icon .build/FilmShelf.iconset
python3 tools/pack_icon.py
app="$stage/$product"
assets="$app/Contents/Resources"
mkdir -p "$assets/UI" "$app/Contents/MacOS" "$assets/camera/vendor" "$assets/docs"
swiftc "${swiftargs[@]}" -O App/*.swift -o "$app/Contents/MacOS/FilmShelf"
cp App/Info.plist "$app/Contents/"
if [[ ${1:-} == --public ]]; then
    plist="$app/Contents/Info.plist"
    plutil -replace CFBundleIdentifier -string "$identifier" "$plist"
    plutil -replace CFBundleDisplayName -string FilmShelf "$plist"
    plutil -replace CFBundleName -string FilmShelf "$plist"
    plutil -replace NSHumanReadableCopyright -string 'FilmShelf 独立摄影工具 · 内含原创演示配方及配色示意图。' "$plist"
fi
cp "$library/recipes.sqlite" .build/FilmShelf.icns "$assets/"
cp App/index.html App/*.js App/*.css "$assets/UI/"
cp -R "$library/photos" "$assets/UI/"
cp docs/FORMAT.md docs/SOURCES.md docs/DISCLAIMER.md "$assets/docs/"
mkdir -p "$assets/recipeio"
cp recipeio/*.py "$assets/recipeio/"
cp -R camera/bridge.py camera/direct.py camera/legacy.py camera/LICENSES camera/README.md "$assets/camera/"
cp camera/vendor/{xt3.yaml,modules.zip,libusb-1.0.dylib} "$assets/camera/vendor/"
cp camera/DIRECT.md "$assets/camera/"
python3 -I -S -B tools/embed_runtime.py "$app"
helper="$app/Contents/MacOS/FilmUSB"
"$helper" -I -S -B "$assets/recipeio/cli.py" --check
"$helper" -I -S -B Tests/test_exchange.py -q
printf '%s' '{"action":"diagnose"}' | "$helper" -I -S -B "$assets/camera/bridge.py" | python3 -c 'import json,sys; result=json.load(sys.stdin); assert result["ok"]; json.dump(result["profiles"],sys.stdout,indent=2)' > "$assets/camera/profiles.json"
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --deep --strict --verbose "$app"
swiftc "${swiftargs[@]}" App/{Host,Studio,PhotoSelection,Develop,Batch,CameraLink,USBWatcher}.swift Tests/HostTests.swift -o .build/HostTests
.build/HostTests "$assets" "$@"
swiftc "${swiftargs[@]}" App/{USBWatcher,CameraLink}.swift Tests/CameraLinkTests.swift -o .build/CameraLinkTests
.build/CameraLinkTests
swiftc "${swiftargs[@]}" App/USBWatcher.swift Tests/USBWatcherTests.swift -o .build/USBWatcherTests
.build/USBWatcherTests
swiftc "${swiftargs[@]}" App/PhotoSelection.swift Tests/ImportTests.swift -o .build/ImportTests
.build/ImportTests
swiftc "${swiftargs[@]}" App/Batch.swift Tests/BatchTests.swift -o .build/BatchTests
.build/BatchTests
if [ -e "$output/$product" ]; then
    [ "$(plutil -extract CFBundleIdentifier raw -o - "$output/$product/Contents/Info.plist")" = "$identifier" ] || exit 1
    mv "$output/$product" "$stage/previous.app"
fi
mv "$app" "$output/$product"
echo "Ready: $output/$product"
