#!/usr/bin/env bash
# Run only on a dedicated API 34/35 ARM64 emulator with no hardware passthrough.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${ANDROID_SERIAL:?Select a dedicated emulator}" in
    emulator-[0-9]*) ;;
    *) echo "Use an emulator" >&2; exit 2 ;;
esac
export PATH="$ANDROID_HOME/build-tools/35.0.0:$ANDROID_HOME/platform-tools:$PATH"
[ "$(adb shell getprop ro.kernel.qemu)" = 1 ]
case "$(adb shell getprop ro.build.version.sdk)" in 34|35) ;; *) exit 2 ;; esac
GRADLE_USER_HOME="${GRADLE_USER_HOME:-$HOME/.gradle}"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
mkdir -p build
tmp=$(mktemp -d build/smoke.XXXXXXXX)
mkdir -p "$tmp"/{classes,dex,fixtures}
cp tests/test_mobile.py ../camera/test_{bridge,catalog,legacy}.py "$tmp/fixtures/"
chaquo=$(find "$GRADLE_USER_HOME/caches/modules-2/files-2.1/com.chaquo.python.runtime/chaquopy_java" -name '*.jar'|head -1)
javac --release 8 -cp "$jar:$chaquo" -d $tmp/classes tests/Smoke.java
d8 --lib "$jar" --classpath "$chaquo" --min-api 28 --output $tmp/dex $tmp/classes/io/github/sky163zy/tests/*.class
for edition in "${@:-community}";do
  id=io.github.sky163zy.filmshelf
  if [ "$edition" = full ];then id=$id.full;fi
  echo "<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\" package=\"io.github.sky163zy.tests\"><uses-sdk android:minSdkVersion=\"28\" android:targetSdkVersion=\"35\"/><application/><instrumentation android:name=\".Smoke\" android:targetPackage=\"$id\"/></manifest>" > $tmp/AndroidManifest.xml
  aapt2 link -A $tmp/fixtures -I "$jar" --manifest $tmp/AndroidManifest.xml -o $tmp/smoke.apk
  (cd $tmp/dex; zip -q ../smoke.apk classes.dex)
  apksigner sign --ks "${SMOKE_KEYSTORE:-$HOME/.android/debug.keystore}" --ks-pass "${SMOKE_PASS:-pass:android}" "$tmp/smoke.apk"
  adb install --no-incremental -r "$tmp/smoke.apk"
  adb shell am instrument -e edge "${EDGE_SWIPE:-false}" -w io.github.sky163zy.tests/.Smoke | tee "$tmp/$edition.log"
  grep -q "result=PASS $id " "$tmp/$edition.log"
  for img in home keyboard landscape detail usb banks; do
    adb exec-out cat "/sdcard/Android/data/$id/files/$img.png" > "$tmp/$edition-$img.png"
  done
done
echo "Screenshots saved in $tmp"
