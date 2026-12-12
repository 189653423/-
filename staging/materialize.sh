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
test "$(git hash-object "$patch")" = d3c4e9481b111266ead33bf8028639f068480d96
(cd "$target"; git apply --check --whitespace=nowarn "$patch"; git apply --whitespace=nowarn "$patch")
chmod +x "$target"/scripts/*.sh
test -f "$target/gpu/patches/metal2vulkan/0037-Cache-Vulkan-image-format-capability-queries.patch"
echo "Prepared phase 1 source (no APK build)"
