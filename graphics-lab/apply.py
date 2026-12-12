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


# Recover an Android performance hint session invalidated during a run.
p=src/'gpu/host/frame_hint.hpp'; s=p.read_text()
replace('if (actual_ns <= 0 || period_ns <= 0 || actual_ns >= kSecondNs) return;',
        'if (actual_ns <= 0 || period_ns <= 0 || actual_ns >= kSecondNs || period_ns >= kSecondNs) return;')
replace('    seams_.report(session_, reported_ns);\n    note(now, actual_ns);','''    if (seams_.report(session_, reported_ns) != 0) {
      // A hint session can become invalid when Android changes the process state.
      // Retry after the normal scan interval, even if the thread set did not change.
      seams_.close(session_);
      session_ = nullptr;
      tids_.clear();
      all_.clear();
      threads_at_ = now;
      last_report_at_ = -1;
      say_("the frame hint: report failed; recreating session on next scan");
      return;
    }
    note(now, actual_ns);''')
p.write_text(s)
p=src/'tests/host/framehinttest.cpp'; s=p.read_text()
replace('int creates = 0, sets = 0, closes = 0, scans = 0;', 'int creates = 0, sets = 0, closes = 0, scans = 0;\n  int report_error = 0;')
replace('g->reports.push_back(actual); return 0;', 'g->reports.push_back(actual); return g->report_error;')
replace('}  // namespace\n\nint main()', '''void test_recover_failed_report() {
  Fake fake;
  g = &fake;
  fake.threads = {101, 102};
  FrameHint hint(seam_say, test_seams(), &fake);
  hint.report(1000000, INT64_MAX);
  check(fake.creates == 0, "invalid refresh period rejected before arithmetic");
  hint.report(4000000, 8333333);
  fake.report_error = -1;
  fake.now = 100000000;
  hint.report(4000000, 8333333);
  check(fake.closes == 1 && fake.creates == 1, "failed report closes invalid session");
  fake.report_error = 0;
  fake.now += 1999999999;
  hint.report(4000000, 8333333);
  check(fake.creates == 1, "no retry storm before normal scan interval");
  fake.now++;
  hint.report(4000000, 8333333);
  check(fake.creates == 2 && fake.reports.size() == 3, "unchanged thread set recovers after failure");
}

}  // namespace

int main()''')
replace('  test_recreate_without_set_threads();','  test_recreate_without_set_threads();\n  test_recover_failed_report();')
p.write_text(s)


# A failed update of the ADPF target can invalidate the session too. Do not
# send a binder request on every subsequent frame, or report against a stale target.
p=src/'gpu/host/frame_hint.hpp'; s=p.read_text()
replace('''    if (effective_target != target_ns_ && seams_.update_target(session_, effective_target) == 0)
      target_ns_ = effective_target;''','''    if (effective_target != target_ns_) {
      if (seams_.update_target(session_, effective_target) != 0) {
        invalidate_session(now, "target update failed");
        return;
      }
      target_ns_ = effective_target;
    }''')
replace('''      seams_.close(session_);
      session_ = nullptr;
      tids_.clear();
      all_.clear();
      threads_at_ = now;
      last_report_at_ = -1;
      say_("the frame hint: report failed; recreating session on next scan");''',
'''      invalidate_session(now, "report failed");''')
replace('''  // What a test leaves out: the platform's own.
''','''  // Both reporting and changing the target can fail when Android invalidates
  // a session. Recover at the ordinary scan interval, even with unchanged TIDs.
  void invalidate_session(int64_t now, const char* reason) {
    seams_.close(session_);
    session_ = nullptr;
    tids_.clear();
    all_.clear();
    threads_at_ = now;
    last_report_at_ = -1;
    say_("the frame hint: %s; recreating session on next scan", reason);
  }

  // What a test leaves out: the platform's own.
''')
p.write_text(s)
p=src/'tests/host/framehinttest.cpp'; s=p.read_text()
replace('  int report_error = 0;', '  int report_error = 0, target_error = 0;')
replace('g->targets.push_back(target); return 0;', 'g->targets.push_back(target); return g->target_error;')
replace('}  // namespace\n\nint main()', '''void test_recover_failed_target_change() {
  Fake fake;
  g = &fake;
  fake.threads = {101, 102};
  FrameHint hint(seam_say, test_seams(), &fake);
  hint.report(4000000, 8333333);
  check(fake.creates == 1 && fake.targets.size() == 1 && fake.reports.size() == 1,
        "valid initial session");
  fake.now = 100000000;
  fake.target_error = -1;
  hint.report(4000000, 16666667);
  check(fake.closes == 1 && fake.targets.size() == 2 && fake.reports.size() == 1,
        "failed refresh target closes invalid session without stale report");
  for (int i = 0; i < 119; ++i) {
    fake.now += 8333333;
    hint.report(4000000, 16666667);
  }
  check(fake.creates == 1 && fake.targets.size() == 2 && fake.reports.size() == 1,
        "no per-frame target retry or stale report");
  fake.target_error = 0;
  fake.now = 2099999999;
  hint.report(4000000, 16666667);
  check(fake.creates == 1, "target failure honors scan interval");
  fake.now++;
  hint.report(4000000, 16666667);
  check(fake.creates == 2 && fake.targets.size() == 3 && fake.targets.back() == 12500000 &&
        fake.reports.size() == 2, "target and reporting recover with unchanged TIDs");
}

}  // namespace

int main()''')
replace('  test_recover_failed_report();', '  test_recover_failed_report();\n  test_recover_failed_target_change();')
p.write_text(s)


# A late control-ring reply may not invalidate a newer accepted present.
p=src/'gpu/host/gpu-host.cpp'; s=p.read_text()
replace('if (surface == refused_surface_) return kIOReturnUnsupported;', 'if (refused_surface_.refused(surface)) return kIOReturnUnsupported;')
replace('''    if (status == RGFX_STATUS_OK) {
      refused_surface_ = 0;
    } else {''','''    refused_surface_.answer(seqno, it->second, status == RGFX_STATUS_OK);
    if (status != RGFX_STATUS_OK) {''')
replace('      refused_surface_ = it->second;\n','')
replace('  uint32_t refused_surface_ = 0;', '  idroid_graphics::PresentRefusal refused_surface_;')
p.write_text(s)
