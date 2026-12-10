#!/bin/bash
# Builds the tiny test APKs in this folder, signed with two throwaway keys made on the fly.
# The keys live in a temp folder and are deleted afterwards: they sign nothing real.
# Needs the Android SDK (build-tools 35.0.0, platform 35) and a JDK (keytool).
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BT="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-35/android.jar"
JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21}"
export PATH="$JAVA_HOME/bin:$PATH"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT

for k in A B; do
  keytool -genkeypair -keystore "$T/$k.jks" -alias test -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass testpass -keypass testpass -dname "CN=Apkyard test key $k" >/dev/null 2>&1
done

# app <package> <label> <icon: vector|png> <code> <name> <key> <out>
app() {
  local pkg=$1 label=$2 icon=$3 code=$4 name=$5 key=$6 out=$7 d="$T/src-$7"
  mkdir -p "$d/res/values"
  cat > "$d/AndroidManifest.xml" <<XML
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="$pkg">
  <application android:label="@string/app_name" android:icon="@mipmap/ic_launcher" android:hasCode="false"/>
</manifest>
XML
  echo "<resources><string name=\"app_name\">$label</string><color name=\"bg\">#E5398A</color></resources>" > "$d/res/values/strings.xml"
  if [ "$icon" = gradient ]; then
    # Background: a vector filled with a gradient colour resource (top #102030 → bottom #F0E0D0).
    # Foreground: an inline <inset> around a PNG, as Flutter's launcher-icon tool writes it.
    mkdir -p "$d/res/mipmap-anydpi-v26" "$d/res/drawable" "$d/res/color" "$d/res/drawable-nodpi"
    cat > "$d/res/mipmap-anydpi-v26/ic_launcher.xml" <<XML
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
  <background android:drawable="@drawable/bg"/>
  <foreground><inset android:drawable="@drawable/dot" android:inset="25%"/></foreground>
</adaptive-icon>
XML
    cat > "$d/res/color/grad.xml" <<XML
<gradient xmlns:android="http://schemas.android.com/apk/res/android" android:type="linear"
    android:startX="54" android:startY="0" android:endX="54" android:endY="108"
    android:startColor="#FF102030" android:endColor="#FFF0E0D0"/>
XML
    cat > "$d/res/drawable/bg.xml" <<XML
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp"
    android:viewportWidth="108" android:viewportHeight="108">
  <path android:fillColor="@color/grad" android:pathData="M0,0 H108 V108 H0 Z"/>
</vector>
XML
    python3 -c "
import struct, zlib
w = h = 64
raw = b''.join(b'\x00' + bytes((250, 200, 20)) * w for _ in range(h))
def chunk(t, data): return struct.pack('>I', len(data)) + t + data + struct.pack('>I', zlib.crc32(t + data) & 0xffffffff)
png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')
open('$d/res/drawable-nodpi/dot.png', 'wb').write(png)"
  elif [ "$icon" = vector ]; then
    mkdir -p "$d/res/mipmap-anydpi-v26" "$d/res/drawable"
    cat > "$d/res/mipmap-anydpi-v26/ic_launcher.xml" <<XML
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
  <background android:drawable="@color/bg"/>
  <foreground android:drawable="@drawable/fg"/>
</adaptive-icon>
XML
    cat > "$d/res/drawable/fg.xml" <<XML
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp"
    android:viewportWidth="108" android:viewportHeight="108">
  <path android:fillColor="#FFFFFF" android:pathData="M40,40 H68 V68 H40 Z"/>
</vector>
XML
  else
    mkdir -p "$d/res/mipmap-xxhdpi"
    python3 -c "
import struct, zlib
w = h = 144
raw = b''.join(b'\x00' + bytes((20, 160, 150)) * w for _ in range(h))
def chunk(t, data): return struct.pack('>I', len(data)) + t + data + struct.pack('>I', zlib.crc32(t + data) & 0xffffffff)
png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')
open('$d/res/mipmap-xxhdpi/ic_launcher.png', 'wb').write(png)"
  fi
  "$BT/aapt2" compile --dir "$d/res" -o "$d/res.zip"
  "$BT/aapt2" link -o "$d/unsigned.apk" -I "$JAR" --manifest "$d/AndroidManifest.xml" "$d/res.zip" \
    --min-sdk-version 26 --target-sdk-version 35 --version-code "$code" --version-name "$name"
  "$BT/zipalign" -f 4 "$d/unsigned.apk" "$d/aligned.apk"
  "$BT/apksigner" sign --ks "$T/$key.jks" --ks-pass pass:testpass --key-pass pass:testpass --out "$out" "$d/aligned.apk"
  rm -f "$out.idsig"
}

app com.example.alpha "Alpha Notes" vector 1 1.0 A alpha-1.apk
app com.example.alpha "Alpha Notes" vector 2 2.0 A alpha-2.apk
app com.example.alpha "Alpha Notes" vector 2 2.0-other A alpha-2-other.apk
app com.example.alpha "Alpha Notes" vector 3 3.0 B alpha-3-keyB.apk
app com.example.alpha "Alpha Notes" vector 3 3.0 A alpha-3.apk
app com.example.beta "Beta Radio" png 1 1.0 A beta-1.apk
app com.example.gamma "Gamma Clock" gradient 1 1.0 A gamma-1.apk

fp() { "$BT/apksigner" verify --print-certs "$1" | sed -n 's/.*certificate SHA-256 digest: //p' | head -1; }
{ echo "A $(fp alpha-1.apk)"; echo "B $(fp alpha-3-keyB.apk)"; } > keys.txt
ls -la *.apk; cat keys.txt
