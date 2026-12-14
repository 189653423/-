#!/usr/bin/env python3
"""CI-only reduce successful/routine IOSurface request tracing.

Apply to the pinned upstream tree. Keep actual unsupported-method return
codes and errors unchanged. No GPU semantics, scheduling, privileges or
watchdog policy changes. This is a logging overhead candidate, not a proven
fix for scene-create or a FileProvider callback.
"""
from pathlib import Path
import sys
PATCHES={
    "kernel/iokit.cpp": [
        [
            "      if (log_on(Log::kMissing) && !gpu_call && !frame_call) {\n        char hex[400] = {};",
            "      // Routine IOSurface requests are very frequent. Retain all actual\n      // method-return errors below; raw request tracing is opt-in.\n      const bool routine_surface = cls == \"IOSurfaceRoot\" && !async &&\n                                   (selector == 0 || selector == 9 || selector == 20 || selector == 27);\n      if ((log_on(Log::kTrap) || (log_on(Log::kMissing) && !routine_surface)) && !gpu_call && !frame_call) {\n        char hex[400] = {};"
        ]
    ],
    "kernel/iosurface.cpp": [
        [
            "      ILOG(kMissing, \"IOSurface create id %u",
            "      ILOG(kTrap, \"IOSurface create id %u"
        ]
    ]
}
def apply(root):
    # Validate all anchors before writing either source.
    updated={}
    for rel,edits in PATCHES.items():
        p=root/rel
        source=p.read_text()
        for before,after in edits:
            if source.count(before)!=1:
                raise ValueError(f"{rel}: unexpected upstream logging anchor")
            source=source.replace(before,after,1)
        updated[p]=source
    for p,s in updated.items():p.write_text(s)

if __name__=="__main__":
    apply(Path(sys.argv[1]))
