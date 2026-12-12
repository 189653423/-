#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
target="${1:?target source directory required}"
mkdir -p "$target"
target="$(cd "$target" && pwd)"
archive="$(mktemp)"
trap 'rm -f "$archive"' EXIT
cat "$repo"/source-chunks/source-* > "$archive"
tar -xzf "$archive" -C "$target"
test -f "$target/app/AndroidManifest.xml"
test -f "$target/kernel/shm.cpp"
patch="$repo/staging/phase1.patch"
test "$(git hash-object "$patch")" = 736b2f71bd99bc8f025367d4996485ca6786646d
(cd "$target"; git apply --check --whitespace=nowarn "$patch"; git apply --whitespace=nowarn "$patch")
chmod +x "$target"/scripts/*.sh
test -f "$target/gpu/patches/metal2vulkan/0037-Cache-Vulkan-image-format-capability-queries.patch"
echo "Prepared phase 1 source (no APK build)"
