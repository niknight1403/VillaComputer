#!/usr/bin/env bash
# Called only by the hosted-runner smoke check.
set -euo pipefail

sdk_root="$1"
work="$(mktemp -d "$2/vc-sdk.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
base='https://dl.google.com/android/repository'
image_dir="$sdk_root/system-images/android-34/google_apis"

download_and_unpack() {
  local url="$1" digest="$2" destination="$3" package="$4"
  mkdir -p "$destination"
  # Do not replace a package already present on a runner.
  if [[ -e "$destination/$package" ]]; then
    echo "Expected a fresh SDK directory: $destination/$package"
    return 1
  fi
  printf 'Loading %s\n' "$url"
  curl --proto '=https' --proto-redir '=https' --fail --silent --show-error \
    --location --connect-timeout 15 --max-time 300 --output "$work/package.zip" "$url"
  printf '%s  %s\n' "$digest" "$work/package.zip" | sha256sum --check
  unzip -q "$work/package.zip" -d "$destination"
  rm -- "$work/package.zip"
}

# GitHub's Ubuntu x64 image supplies the platform tools; fail if missing.
timeout 15s "$sdk_root/platform-tools/adb" version
download_and_unpack "$base/emulator-linux_x64-16970787.zip" \
  a4405349d8a9c52136ab7861e5331dc40e85574bd91cb8889a298a2ff4c52e26 "$sdk_root" emulator
timeout 15s "$sdk_root/emulator/emulator" -version
download_and_unpack "$base/sys-img/google_apis/x86_64-34_r14.zip" \
  783a40134baf4f3012d4464fbe1571b1612a0dbd2e7a44d14bd8328923443833 "$image_dir" x86_64
grep -Fx 'AndroidVersion.ApiLevel=34' "$image_dir/x86_64/source.properties"
grep -Fx 'SystemImage.Abi=x86_64' "$image_dir/x86_64/source.properties"
grep -Fx 'SystemImage.TagId=google_apis' "$image_dir/x86_64/source.properties"
