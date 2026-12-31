#!/bin/zsh
# 설치용 앱 만들기.  own: 이 Mac 전용 (이 폴더를 그대로 씀)   share: 나눠 줄 앱과 설치 파일 (개인 자료 없음)
#   tools/build_install_mac.sh own   결과폴더
#   tools/build_install_mac.sh share 결과폴더 파이썬폴더 numpy가_있는_폴더
set -eu
version=2.0
here="${0:A:h}"; root="${here:h}"
mode="$1"; out="${2:A}"
[[ "$mode" == own || "$mode" == share ]] || { echo "own 또는 share"; exit 1; }
app="$out/Brain trading.app"; box="$app/Contents"
[[ -e "$app" ]] && { echo "이미 있습니다: $app"; exit 1; }
mkdir -p "$box/MacOS" "$box/Resources"
cache="${TMPDIR:-/tmp}/brain-trading-swift-cache"
swiftc -module-cache-path "$cache" -target arm64-apple-macosx14.0 -O "$here/brain_launcher.swift" -o "$box/MacOS/BrainTrading"
cp "${BRAIN_ICON:-$root/Brain trading.app/Contents/Resources/Brain.icns}" "$box/Resources/Brain.icns"
id=app.braintrading.engine.launcher; [[ "$mode" == share ]] && id=app.braintrading.shared
cat > "$box/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Brain trading</string>
<key>CFBundleDisplayName</key><string>Brain trading</string>
<key>CFBundleIdentifier</key><string>$id</string>
<key>CFBundleExecutable</key><string>BrainTrading</string>
<key>CFBundleIconFile</key><string>Brain</string>
<key>CFBundleVersion</key><string>21</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>LSUIElement</key><true/>
<key>NSDocumentsFolderUsageDescription</key><string>문서 폴더에 있는 Brain trading 프로그램과 모의투자 기록을 읽습니다.</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
if [[ "$mode" == own ]]; then
  plutil -insert BrainRoot -string "${BRAIN_ROOT:-$root}" "$box/Info.plist"
else
  py="${3:A}"; np="${4:A}"; site="$box/Resources/python/lib/python3.14/site-packages"; to="$box/Resources/app"
  # 넣을 것만 이름으로 적는다. state, .env, 투자 두뇌, League 가중치는 여기에 없다.
  mkdir -p "$to/engine" "$to/web" "$to/docs" "$to/models"
  cp "$root/app.py" "$to/"; cp "$root"/engine/*.py "$to/engine/"
  cp "$root"/web/*.{html,css,js,svg,png} "$to/web/"; cp -R "$root/web/office" "$to/web/"
  cp "$root/docs/overview.svg" "$root/docs/features.html" "$to/docs/"
  cp "$root/models/fafb783.npz" "$root/models/LICENSE.fly-trader" "$to/models/"
  cp "$here/출처와 라이선스.txt" "$to/"; echo 1 > "$to/PUBLIC_EDITION"
  mkdir -p "$box/Resources/python/bin"
  cp "$py/bin/python3.14" "$box/Resources/python/bin/"
  rsync -a --exclude __pycache__ --exclude site-packages --exclude test --exclude idlelib --exclude tkinter --exclude turtledemo --exclude ensurepip \
    --exclude 'config-*' --exclude '_tkinter*' "$py/lib/python3.14" "$box/Resources/python/lib/"
  mkdir -p "$site"
  rsync -a --exclude __pycache__ --exclude tests "$np"/numpy "$np"/numpy-*.dist-info "$site/"
  lib="$root/.venv/lib/python3.12/site-packages"; [[ -n "${BRAIN_SITE:-}" ]] && lib="$BRAIN_SITE"
  rsync -a --exclude __pycache__ "$lib"/polars "$lib"/_polars_runtime_32 "$lib"/polars*.dist-info "$lib"/certifi "$lib"/certifi-*.dist-info "$site/"
  # 만든 사람의 폴더 이름이 남지 않게 한다.
  sed -i '' "s|$py|/install|g; s|$HOME|/install|g" "$box"/Resources/python/lib/python3.14/_sysconfigdata_*.py
  "$box/Resources/python/bin/python3.14" -E -s -m compileall -q -j 4 -s "$box/Resources" --invalidation-mode unchecked-hash "$box/Resources/python/lib" "$to" >/dev/null
  # 안쪽 실행 파일부터 서명한다.
  find "$box/Resources" -type f \( -name '*.so' -o -name '*.dylib' -o -name 'python3.14' \) -print0 | xargs -0 -P 4 -n 20 codesign --force --sign - 2>/dev/null
fi
if [[ "$mode" == share ]]; then
  found="$(grep -rlaF -e "$HOME" -e "/${HOME:t}/" "$app" || true)"
  [[ -z "$found" ]] || { echo "개인 경로가 남아 있습니다:"; echo "$found"; exit 1; }
fi
plutil -lint "$box/Info.plist"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
"$box/MacOS/BrainTrading" --check

if [[ "$mode" == share ]]; then
  # 설치 파일. 올리기 전에 Apple 개발자 서명과 공증을 하면 받는 사람에게 경고가 뜨지 않는다.
  tray="$(mktemp -d)"; ditto "$app" "$tray/Brain trading.app"; ln -s /Applications "$tray/응용 프로그램"
  cp "$here/먼저 읽어 주세요.txt" "$here/출처와 라이선스.txt" "$tray/"
  hdiutil create -quiet -volname "Brain trading" -srcfolder "$tray" -fs APFS -format ULFO "$out/Brain-trading-$version-설치.dmg"
  hdiutil verify -quiet "$out/Brain-trading-$version-설치.dmg"
  (cd "$out" && shasum -a 256 "Brain-trading-$version-설치.dmg")
fi
