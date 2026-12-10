#!/bin/bash
# Makes the release signing key in keystore/ (not in git). Back it up: every update must use it.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21}/bin:$PATH"
[ -f keystore/key.properties ] && { echo "keystore/ already has a key." >&2; exit 1; }
mkdir -p keystore; chmod 700 keystore
PASS="$(openssl rand -hex 24)"
keytool -genkeypair -keystore keystore/appyard-release.jks -alias appyard -keyalg RSA -keysize 4096 -validity 10950 \
  -storepass "$PASS" -keypass "$PASS" -dname "CN=AppYard, O=OpenVibes" >/dev/null 2>&1
printf 'storeFile=appyard-release.jks\nstorePassword=%s\nkeyAlias=appyard\nkeyPassword=%s\n' "$PASS" "$PASS" > keystore/key.properties
chmod 600 keystore/*
echo "Made keystore/appyard-release.jks"
