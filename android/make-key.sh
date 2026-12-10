#!/bin/bash
# Makes the release signing key in keystore/ (not in git). Back it up: every update must use it.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21}/bin:$PATH"
[ -f keystore/key.properties ] && { echo "keystore/ already has a key." >&2; exit 1; }
mkdir -p keystore; chmod 700 keystore
PASS="$(openssl rand -hex 24)"
keytool -genkeypair -keystore keystore/apkyard-release.jks -alias apkyard -keyalg RSA -keysize 4096 -validity 10950 \
  -storepass "$PASS" -keypass "$PASS" -dname "CN=Apkyard, O=OpenVibes" >/dev/null 2>&1
printf 'storeFile=apkyard-release.jks\nstorePassword=%s\nkeyAlias=apkyard\nkeyPassword=%s\n' "$PASS" "$PASS" > keystore/key.properties
chmod 600 keystore/*
echo "Made keystore/apkyard-release.jks"
