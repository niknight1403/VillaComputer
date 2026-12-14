#!/usr/bin/env bash
# Run only on a fresh isolated GitHub standard runner; never use a connected handset.
set -euo pipefail
export LC_ALL=C
apk="$1"
evidence="$2"
out="$3"
mkdir -p "$out"
pkg=com.villacomputer.app.debug
component="$pkg/com.villacomputer.app.MainActivity"
serial=emulator-5554
adb_cmd() { timeout 35s adb -s "$serial" "$@"; }

[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || {
  echo "Der Test läuft ausschließlich auf einem isolierten GitHub-Runner."; exit 1;
}
[[ -r /dev/kvm && -w /dev/kvm && "$(uname -m)" == x86_64 ]] || {
  echo "Kein funktionaler KVM-Zugriff für den x86_64-Emulator."; exit 1;
}
for directory in "$ANDROID_SDK_ROOT" "$RUNNER_TEMP"; do
  [[ "$(df --output=avail -k "$directory" | tail -1)" -ge 9437184 ]] || {
    echo "Weniger als 9 GiB für SDK oder Emulator verfügbar."; exit 1;
  }
done
read -r digest version < <(python3 - "$evidence" "$GITHUB_SHA" <<'PY'
import json, re, sys
with open(sys.argv[1]) as f:
    e = json.load(f)
a = e["apk"]
assert e["build_type"] == "debug_test_only" and e["release_eligible"] is False
assert e["source_revision_from_ci"] == sys.argv[2] and e["gradle_metadata_matched"] is True
assert a["package"] == "com.villacomputer.app.debug" and type(a["version_code"]) is int
assert re.fullmatch(r"[a-f0-9]{64}", a["sha256"])
print(a["sha256"], a["version_code"])
PY
)
printf '%s  %s\n' "$digest" "$apk" | sha256sum -c

image='system-images;android-34;google_apis;x86_64'
sdk="$ANDROID_SDK_ROOT/cmdline-tools/latest/bin"
# Bypass sdkmanager's broken ZIP extraction while retaining the same official
# API 34 x86_64 image and emulator. Only exact, independently verified bytes
# are extracted. Both ZIPs are deleted as soon as their extraction succeeds.
bash "$(dirname "$0")/prepare_android_emulator_sdk.sh" "$ANDROID_SDK_ROOT" "$RUNNER_TEMP" \
  > "$out/sdk.log" 2>&1 || { tail -40 "$out/sdk.log"; exit 1; }
export PATH="$ANDROID_SDK_ROOT/platform-tools:$PATH"
export ANDROID_AVD_HOME="$RUNNER_TEMP/vc-smoke-avd"
mkdir -p "$ANDROID_AVD_HOME"
printf 'no\n' | timeout 60s "$sdk/avdmanager" create avd --name villa-ci-smoke --package "$image" > "$out/avdmanager.log" 2>&1 || {
  tail -40 "$out/avdmanager.log"; exit 1;
}
emulator="$ANDROID_SDK_ROOT/emulator/emulator"
"$emulator" -avd villa-ci-smoke -port 5554 -accel on -gpu swiftshader_indirect \
  -no-window -no-audio -no-boot-anim -no-snapshot -wipe-data -partition-size 2048 \
  > "$out/emulator.log" 2>&1 &
emu=$!
cleanup() {
  set +e
  adb_cmd emu kill > /dev/null 2>&1
  kill "$emu" > /dev/null 2>&1
  wait "$emu" > /dev/null 2>&1
}
trap cleanup EXIT

deadline=$((SECONDS+240))
while true; do
  kill -0 "$emu" || { tail -60 "$out/emulator.log"; exit 1; }
  if [[ "$(timeout 5s adb -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" == 1 ]]; then
    break
  fi
  (( SECONDS < deadline )) || { tail -60 "$out/emulator.log"; exit 1; }
  sleep 3
done
[[ "$(adb_cmd shell getprop ro.kernel.qemu | tr -d '\r')" == 1 ]]
[[ "$(adb_cmd shell getprop ro.build.version.sdk | tr -d '\r')" == 34 ]]
adb_cmd shell input keyevent 82
adb_cmd shell cmd connectivity airplane-mode enable
adb_cmd shell svc wifi disable
adb_cmd shell svc data disable
[[ "$(adb_cmd shell settings get global airplane_mode_on | tr -d '\r')" == 1 ]]
offline=false
for attempt in {1..15}; do
  connectivity="$(adb_cmd shell dumpsys connectivity | tr -d '\r')"
  if grep -Eq '^Active default network: none[[:space:]]*$' <<< "$connectivity"; then
    offline=true
    break
  fi
  sleep 1
done
[[ "$offline" == true ]] || { echo "Testgerät hat weiterhin ein aktives Standardnetz."; exit 1; }

prior="$(adb_cmd shell pm list packages "$pkg" | tr -d '\r')"
[[ -z "$prior" ]] || { echo "Keine frische Emulator-Installation."; exit 1; }
adb_cmd install "$apk" | tee "$out/install.txt"
grep -Fxq 'Success' "$out/install.txt"
installed="$(adb_cmd shell pm path "$pkg" | tr -d '\r')"
[[ "$installed" =~ ^package:/data/app/.+/base\.apk$ ]]
adb_cmd exec-out cat "${installed#package:}" > "$RUNNER_TEMP/vc-installed-debug.apk"
printf '%s  %s\n' "$digest" "$RUNNER_TEMP/vc-installed-debug.apk" | sha256sum -c
package_info="$(adb_cmd shell dumpsys package "$pkg" | tr -d '\r')"
grep -Eq "versionCode=${version}([[:space:]]|$)" <<< "$package_info"

adb_cmd logcat -b crash -c
adb_cmd shell am start -W -n "$component" | tr -d '\r' | tee "$out/start.txt"
grep -Fxq 'Status: ok' "$out/start.txt"
visible=false
for attempt in {1..6}; do
  rm -f "$out/dashboard.xml"
  if adb_cmd shell uiautomator dump /data/local/tmp/villa-dashboard.xml >/dev/null &&
     adb_cmd pull /data/local/tmp/villa-dashboard.xml "$out/dashboard.xml" >/dev/null &&
     python3 - "$out/dashboard.xml" "$pkg" <<'PY'
import sys, xml.etree.ElementTree as ET
root = ET.parse(sys.argv[1]).getroot()
app = [e for e in root.iter("node") if e.get("package") == sys.argv[2]]
assert any(e.get("text") == "VillaComputer" for e in app), "Missing app title"
assert any("Offline-Cache" in e.get("text", "") for e in app), "Missing offline state"
assert any(e.get("content-desc") == "Einstellungen" for e in app), "Missing settings action"
PY
  then
    visible=true
    break
  fi
  sleep 2
done
[[ "$visible" == true ]]
[[ "$(adb_cmd shell pidof "$pkg" | tr -d '\r')" =~ ^[0-9]+$ ]]
adb_cmd exec-out screencap -p > "$out/dashboard.png"
python3 "$(dirname "$0")/android_emulator_settings.py" "$out"
connectivity="$(adb_cmd shell dumpsys connectivity | tr -d '\r')"
grep -Eq '^Active default network: none[[:space:]]*$' <<< "$connectivity"
adb_cmd logcat -b crash -d -v brief > "$out/crash.txt"
if grep -Fq "Process: $pkg," "$out/crash.txt"; then
  echo "Ein App-Absturz wurde auf dem Emulator erkannt."; exit 1
fi
python3 - "$out/dashboard.png" "$out/emulator-evidence.json" "$GITHUB_SHA" "$digest" "$version" <<'PY'
import json, pathlib, sys
image, path, sha, digest, version = sys.argv[1:]
assert pathlib.Path(image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
pathlib.Path(path).write_text(json.dumps({
    "source_revision_from_ci": sha, "installed_apk_sha256": digest,
    "package": "com.villacomputer.app.debug", "version_code": int(version),
    "api_level": 34, "architecture": "x86_64", "fresh_install": True,
    "dashboard_visible_offline": True, "app_crash_detected": False,
    "http_address_rejected_inline_offline": True, "saved_address_unchanged_after_restart": True,
    "guest_sync_requires_login": True, "guest_sync_queue_empty": True,
    "backend_or_login_tested": False, "physical_device": False,
    "upgrade_tested": False, "release_eligible": False,
}, indent=2) + "\n")
PY
cat "$out/emulator-evidence.json"
