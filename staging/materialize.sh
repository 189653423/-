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
for patch in "$repo"/staging/0*.patch; do
    echo "Checking $patch"
    (cd "$target"; git apply --check "$patch"; git apply "$patch")
done
mkdir -p "$target/experiments"
cp "$repo/perf-lab/cache-vulkan-image-queries.py" "$target/experiments/cache-vulkan-image-queries.py"
chmod +x "$target"/scripts/*.sh
echo "Prepared staged iDroid source (no APK build)"
