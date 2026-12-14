#!/usr/bin/env python3
"""Move high-frequency Mach-right diagnostics to the existing detailed log level.

Three logging guards only; no IPC, scheduler, watchdog, permission or guest
timing semantics changed. kLoad remains available for native exec proof and
kMissing plus unconditional fatal/watchdog evidence remain enabled.
"""
from pathlib import Path
import sys
ANCHORS=(
    ("  if (log_on(Log::kLoad)) {\n    for (uint32_t i = 0; i < m->ndesc; ++i)","  if (log_on(Log::kTrap)) {\n    for (uint32_t i = 0; i < m->ndesc; ++i)"),
    ("ILOG(kLoad, \"ipc: receive right of port %u arrives","ILOG(kTrap, \"ipc: receive right of port %u arrives"),
    ("ILOG(kLoad, \"ipc: receive right of port %u leaves","ILOG(kTrap, \"ipc: receive right of port %u leaves"),
)
def transform(source):
    for before,after in ANCHORS:
        if source.count(before)!=1:
            raise ValueError("unexpected upstream IPC logging anchor")
        source=source.replace(before,after,1)
    return source

def apply(root):
    path=root/"kernel/ipc.cpp"
    source=path.read_text()
    path.write_text(transform(source))

if __name__=="__main__":
    apply(Path(sys.argv[1]))
