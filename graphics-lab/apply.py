#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path
src=Path(sys.argv[1]); here=Path(__file__).resolve().parent
p=src/'gpu/host/gpu-host.cpp'; s=p.read_text()
def replace(a,b):
    global s
    if s.count(a)!=1: raise RuntimeError('missing or ambiguous: '+a[:120])
    s=s.replace(a,b)
replace('#include "reply_waiter.hpp"','#include "reply_waiter.hpp"\n#include "frame_state.hpp"')
replace('std::vector<std::pair<uint64_t, uint64_t>> writes;  // (queue, seqno) of the buffers that write it, not retired','idroid_graphics::SurfaceWrites writes;  // highest outstanding write per queue')
replace('''            if (pending != copies_.end()) {
              pending->second = true;
              copy_changed_.notify_all();
            }''','''            if (pending != copies_.end() && idroid_graphics::copy_finished(pending->second))
              copy_changed_.notify_all();''')
replace('it->second.writes.emplace_back(words[0], words[1]);','idroid_graphics::note_write(it->second.writes, words[0], words[1]);')
replace('''          b.writes.erase(std::remove_if(b.writes.begin(), b.writes.end(),
                                        [&](const auto& w) { return w.first == in[0] && w.second <= in[1]; }),
                         b.writes.end());''','''          idroid_graphics::retire_write(b.writes, in[0], in[1]);''')
replace('''        now.writes.erase(std::remove_if(now.writes.begin(), now.writes.end(),
                                        [&](const auto& w) {
                                          return std::find(writes.begin(), writes.end(), w) != writes.end();
                                        }),
                         now.writes.end());''','''        idroid_graphics::retire_snapshot(now.writes, writes);''')
replace('''    auto pending = copies_.emplace(seqno, false).first;
    display_out_->note_presented();
    const bool drawn =
        copy_changed_.wait_for(hold, std::chrono::milliseconds(kPresentDrawnMs), [&] { return pending->second; });
    if (drawn)''','''    auto pending = copies_.emplace(seqno, idroid_graphics::FrameState::pending).first;
    display_out_->note_presented();
    copy_changed_.wait_for(hold, std::chrono::milliseconds(kPresentDrawnMs),
                           [&] { return idroid_graphics::frame_finished(pending->second); });
    const bool drawn = pending->second == idroid_graphics::FrameState::copied;
    const bool refused = pending->second == idroid_graphics::FrameState::refused;
    if (drawn)''')
replace('else if (++presents_not_drawn_ <= 10 || presents_not_drawn_ % 256 == 0)','else if (!refused && (++presents_not_drawn_ <= 10 || presents_not_drawn_ % 256 == 0))')
replace('''    if (drawn && since_ns && period_ns && g_frame_hint) {''','''    if (refused) return kIOReturnUnsupported;  // use the existing copied-panel fallback immediately
    if (drawn && since_ns && period_ns && g_frame_hint) {''')
replace('''      // A refused replacement leaves the previous surface on the display.
      if (seqno == shown_seqno_) shown_block_ = 0;''','''      // A refused replacement leaves the previous surface on the display.
      auto pending = copies_.find(seqno);
      if (pending != copies_.end() && idroid_graphics::copy_refused(pending->second))
        copy_changed_.notify_all();
      if (seqno == shown_seqno_) shown_block_ = 0;''')
replace('std::map<uint64_t, bool> copies_;  // one entry per caller waiting for its own draw','std::map<uint64_t, idroid_graphics::FrameState> copies_;  // each caller waits for its own draw or refusal')
p.write_text(s)
for name,dest in [('frame_state.hpp','gpu/host/frame_state.hpp'),('frame_state_test.cpp','tests/host/frame_state_test.cpp')]:
    p=src/dest
    if p.exists(): raise RuntimeError('already applied: '+str(p))
    p.write_bytes((here/name).read_bytes())
