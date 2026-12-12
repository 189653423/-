#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Apply and verify the original pinned series first. Generate the canonical
# integration patch from that exact tree, once per materialized source.
# The original script saves and re-verifies the series; no checks are skipped.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
original="$here/gpu-sources-pinned.sh"
if [ "${1:-}" = save ]; then exec bash "$original" "$@"; fi
bash "$original" "$@"
. "$here/../gpu/env.sh"
for name in metal2vulkan reims-vgpu; do
    if [ "$#" -gt 0 ] && ! printf '%s\n' "$@" | grep -Fxq "$name"; then continue; fi
    dir="$GPU_SRC/$name"
    patches="$REPO/gpu/patches/$name"
    if [ "$name" = metal2vulkan ]; then
        count=38
        subject="iDroid runtime integration boundary"
    else
        count=20
        subject="iDroid driver integration boundary"
    fi
    actual="$(find "$patches" -maxdepth 1 -name '*.patch' | wc -l | tr -d ' ')"
    if [ "$actual" -eq "$((count + 1))" ] &&
        git -C "$dir" log -1 --format=%s | grep -Fxq "$subject"; then
        continue
    fi
    test "$actual" -eq "$count"
    test "$(git -C "$dir" rev-parse HEAD)" = "$(git -C "$dir" rev-parse refs/idroid/applied)"
    test -z "$(git -C "$dir" status --porcelain)"
    python3 "$REPO/gpu/runtime-boundary.py" "$name" "$dir"
    git -C "$dir" diff --check
    git -C "$dir" add -u
    GIT_AUTHOR_NAME=iDroid GIT_AUTHOR_EMAIL=idroid@localhost \
        GIT_AUTHOR_DATE=2026-12-12T00:00:00Z \
        GIT_COMMITTER_NAME=iDroid GIT_COMMITTER_EMAIL=idroid@localhost \
        GIT_COMMITTER_DATE=2026-12-12T00:00:00Z \
        git -C "$dir" -c commit.gpgsign=false commit -m "$subject"
    bash "$original" save "$name"
    bash "$original" "$name"
done
