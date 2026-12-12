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
camera_patch="$repo/staging/camera-clock-v2.patch"
test "$(git hash-object "$camera_patch")" = ef50a20ad9187b2b39d8709432ddbe4d3b527469
(cd "$target"; git apply --check --whitespace=nowarn "$camera_patch"; git apply --whitespace=nowarn "$camera_patch")
python3 "$repo/cpu-lab/apply.py" "$target"
python3 "$repo/ram-lab/apply.py" "$target"
python3 "$repo/graphics-lab/apply.py" "$target"
surface_patch="$repo/graphics-lab/iosurface-alignment.patch"
test "$(git hash-object "$surface_patch")" = 73cbcad0ecae9b6e68fb981d3067a8a4034d7984
(cd "$target"; git apply --check --whitespace=nowarn "$surface_patch"; git apply --whitespace=nowarn "$surface_patch")
chmod +x "$target"/scripts/*.sh
test -f "$target/gpu/patches/metal2vulkan/0037-Cache-Vulkan-image-format-capability-queries.patch"
echo "Prepared phase 1 source (no APK build)"
