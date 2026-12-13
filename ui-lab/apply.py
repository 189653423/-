#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 4: keep real iOS preferences and repair stale UI service overrides."""
from pathlib import Path
import sys
import shutil

src=Path(sys.argv[1])
here=Path(__file__).resolve().parent

def edit(path, pairs):
    p=src/path
    s=p.read_text()
    for before, after in pairs:
        if s.count(before)!=1:
            raise RuntimeError(f"{path}: missing/ambiguous {before[:120]}")
        s=s.replace(before,after)
    p.write_text(s)

edit("tools/fwprep/data.go", [
    ('if err := writePlist(filepath.Join(v, "mobile/Library/Preferences/com.apple.purplebuddy.plist"), map[string]any{',
     'if err := updateUIPreferences(filepath.Join(v, "mobile/Library/Preferences/com.apple.purplebuddy.plist"), map[string]any{'),
    ('"HSA2UpgradeMiniBuddy3Ran": true, "PaymentMiniBuddy4Ran": true, "Language": "en-US", "Locale": "en_US"}); err != nil {',
     '"HSA2UpgradeMiniBuddy3Ran": true, "PaymentMiniBuddy4Ran": true}, map[string]any{"Language": "en-US", "Locale": "en_US"}, nil); err != nil {'),
    ('if err := writePlist(filepath.Join(v, "mobile/Library/Preferences/com.apple.nanobuddy.plist"), map[string]any{\n\t\t\t"ForceNoBuddy": true, "SetupDone": true}); err != nil {',
     'if err := updateUIPreferences(filepath.Join(v, "mobile/Library/Preferences/com.apple.nanobuddy.plist"), map[string]any{\n\t\t\t"ForceNoBuddy": true, "SetupDone": true}, nil, nil); err != nil {'),
    ('''	if lockscreen {
		os.Remove(filepath.Join(managed, "com.apple.springboard.plist"))
	} else if err := writePlist(filepath.Join(managed, "com.apple.springboard.plist"), map[string]any{"SBDontLockEver": true}); err != nil {
		return err
	}''',
     '''	if err := configureUILockScreen(managed, lockscreen); err != nil {
		return err
	}'''),
    ('if err := writePlist(filepath.Join(managed, ".GlobalPreferences.plist"), map[string]any{"CAEnableDeepFramebuffer": false}); err != nil {',
     'if err := ensureUIFramebuffer(root); err != nil {'),
    ('''	for _, label := range launchdReenabledLabels {
		delete(disabled, label)
	}
	for _, label := range disabledLabels(watch) {''',
     '''	for _, label := range launchdReenabledLabels {
		delete(disabled, label)
	}
	if !watch {
		for _, label := range uiRequiredLaunchdLabels {
			delete(disabled, label)
		}
	}
	for _, label := range disabledLabels(watch) {'''),
])
edit("tools/fwprep/launchd.go", [
    ('const launchdPruneVersion = "p1-2-v11\\n"', 'const launchdPruneVersion = "p1-2-v12-ui\\n"'),
    ('''	if err := refreshWatchCachePatches(*root); err != nil {
		return err
	}
	return ensureOwnJobs(*root)''',
     '''	if err := refreshWatchCachePatches(*root); err != nil {
		return err
	}
	if !isWatch(*root) {
		if err := ensureUIFramebuffer(*root); err != nil {
			return err
		}
	}
	return ensureOwnJobs(*root)''')
])

# The plist is now parsed by fwprep job, which already runs before boot. Remove
# Java's text search and destructive single-key rewrite; leave its other duties.
p=src/"app/src/dev/idroid/panel/GuestFiles.java"
s=p.read_text()
call="        shallowFramebuffer(root);\n"
start=s.index("    /**\n     * Core Animation composites into an 8-bit framebuffer:")
end=s.index("    /**\n     * fwprep owns the job cache",start)
if s.count(call)!=1: raise RuntimeError("shallowFramebuffer call changed")
s=s[:start]+s[end:]
s=s.replace(call,"")
s=s.replace(" * The app also installs the managed preference for an 8-bit framebuffer.", " * fwprep job also ensures the existing managed framebuffer compatibility preference.")
p.write_text(s)

for name in ["ui_preferences.go","ui_preferences_test.go"]:
    p=src/"tools/fwprep"/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
print("Stage 4: merge preferences; restore required UI service overrides")

# Preserve a previously installed system app until a replacement has actually
# reached /Applications (or the existing poster staging directory).
p=src/"tools/fwprep/data.go"
s=p.read_text()
begin=s.index("func moveReplace(src, dst string) error {")
end=s.index("// stageSystemApps",begin)
s=s[:begin]+s[end:]
anchor='\tapps := filepath.Join(root, "Applications")\n'
if s.count(anchor)!=1: raise RuntimeError("stageSystemApps anchor changed")
s=s.replace(anchor,anchor+'''
	for _, dir := range []string{apps, pruned} {
		if err := recoverStagedApps(dir); err != nil {
			return err
		}
	}
''')
p.write_text(s)
for name in ["ui_stage_apps.go","ui_stage_apps_test.go"]:
    p=src/"tools/fwprep"/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Touch IDs -1 (free) and -2 (synthetic back) are distinct. Track the
# lifetime of each synthetic gesture so a delayed callback cannot use a
# recycled slot after a disconnect, cancellation, or new gesture.
edit("app/src/dev/idroid/panel/PanelView.java", [
    ("private final int[] pointerOfFinger = new int[MAX_FINGERS];", "private final TouchSlots touchSlots = new TouchSlots(MAX_FINGERS);"),
    ("        java.util.Arrays.fill(pointerOfFinger, -1);\n", ""),
    ("    void cancelTouches() {", "    synchronized void cancelTouches() {"),
    ("            if (pointerOfFinger[f] < 0) continue;  // free, or the back gesture's own\n            link.touch(now, f, PanelLink.CANCEL, fingerX[f], fingerY[f]);\n            pointerOfFinger[f] = -1;",
     """            if (touchSlots.isFree(f)) continue;
            link.touch(now, f, PanelLink.CANCEL,
                    f == backFinger ? backX : fingerX[f],
                    f == backFinger ? backY : fingerY[f]);
            touchSlots.release(f);"""),
    ("        if (waking) {\n            waking = false;\n            refreshControls();",
     "        backFinger = -1;\n        backEnding = false;\n        if (waking) {\n            waking = false;\n            refreshControls();"),
    ("    public void onConnection(PanelLink source, boolean isConnected) {", "    public synchronized void onConnection(PanelLink source, boolean isConnected) {"),
    ("        if (!isConnected) java.util.Arrays.fill(pointerOfFinger, -1);",
     """        if (!isConnected) {
            touchSlots.reset();
            backFinger = -1;
            backEnding = false;
            waking = false;
        }"""),
    ("""    private int fingerOf(int pointerId, boolean assign) {
        for (int f = 0; f < MAX_FINGERS; ++f)
            if (pointerOfFinger[f] == pointerId) return f;
        if (assign)
            for (int f = 0; f < MAX_FINGERS; ++f)
                if (pointerOfFinger[f] < 0) {
                    pointerOfFinger[f] = pointerId;
                    return f;
                }
        return -1;
    }""",
     """    private int fingerOf(int pointerId, boolean assign) {
        return touchSlots.find(pointerId, assign);
    }"""),
    ("    private static final int SYNTHETIC = -2;", "    private static final int SYNTHETIC = TouchSlots.SYNTHETIC;"),
    ("    boolean backStart(float touchX, float touchY) {", "    synchronized boolean backStart(float touchX, float touchY) {"),
    ("    void backMove(float touchX, float touchY) {", "    synchronized void backMove(float touchX, float touchY) {"),
    ("    void backEnd(boolean commit) {", "    synchronized void backEnd(boolean commit) {"),
    ("        final int f = backFinger;\n        final float from",
     "        final int f = backFinger;\n        final long lifetime = touchSlots.lifetime(f);\n        final float from"),
    ("""                if (backFinger != f || !backHeld()) return;
                backX = from + (to - from) * step / BACK_END_STEPS;
                link.touch(0, f, PanelLink.MOVE, backX, backY);
                if (step == BACK_END_STEPS) {
                    link.touch(0, f, PanelLink.UP, backX, backY);
                    pointerOfFinger[f] = -1;
                    backFinger = -1;
                }""",
     """                synchronized (PanelView.this) {
                    if (backFinger != f || !touchSlots.holds(f, SYNTHETIC, lifetime)) return;
                    backX = from + (to - from) * step / BACK_END_STEPS;
                    link.touch(0, f, PanelLink.MOVE, backX, backY);
                    if (step == BACK_END_STEPS) {
                        link.touch(0, f, PanelLink.UP, backX, backY);
                        touchSlots.release(f);
                        backFinger = -1;
                        backEnding = false;
                    }
                }"""),
    ("pointerOfFinger[backFinger] != SYNTHETIC", "!touchSlots.isOwner(backFinger, SYNTHETIC)"),
    ("    private boolean touch(MotionEvent e) {", "    private synchronized boolean touch(MotionEvent e) {"),
])
p=src/"app/src/dev/idroid/panel/PanelView.java"
s=p.read_text()
if s.count("pointerOfFinger[f] = -1;") != 2: raise RuntimeError("touch release anchors changed")
s=s.replace("pointerOfFinger[f] = -1;", "touchSlots.release(f);")
# A disconnected input stream must not assign slots to undelivered DOWN events.
anchor="        int action = e.getActionMasked();\n        synchronized (lock) {\n            if (splashStart != 0)"
if s.count(anchor)!=1: raise RuntimeError("touch connection anchor changed")
s=s.replace(anchor,"        int action = e.getActionMasked();\n        synchronized (lock) {\n            if (!connected) return true;\n            if (splashStart != 0)")
p.write_text(s)
for name, dest in [("TouchSlots.java","app/src/dev/idroid/panel"),("TouchSlotsTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# WidgetKit ControlAction requires chronod before its first request, as the
# upstream firmware preparation documents. Repair the active cache even if
# its migration stamp is current, without touching unrelated jobs.
edit("tools/fwprep/launchd.go", [
    ("""	if !ownJobs(root, lds) {
		return nil
	}""",
     """	uiChanged, err := ensureUIControlJob(cachePath, lds)
	if err != nil {
		return err
	}
	if !ownJobs(root, lds) && !uiChanged {
		return nil
	}"""),
])
for name in ["ui_control_job.go","ui_control_job_test.go"]:
    p=src/"tools/fwprep"/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Reuse the parent lookup within a single getattrlistbulk call, not across
# calls or directory descriptors. Keep the existing per-entry stat, access
# metadata, mount-root numbering and inode-to-path recording.
edit("kernel/bsd_fs.cpp", [
    ('#include "darwin.h"', '#include "darwin.h"\n#include "bsd_bulk_parent.h"'),
    ('uint64_t size, uint64_t options, int fd = -1) {',
     'uint64_t size, uint64_t options, int fd = -1, BulkParentLookup* bulk_parent = nullptr) {'),
    ("""        } else if (path::resolve(pg, true, ph) == 0) {
          struct stat pst{};
          if (stat(ph, &pst) == 0) {
            parent_ino = pst.st_ino;
            record_inode_path(mnt.fsid, parent_ino, pg);
          }
        }""",
     """        } else {
          auto lookup = [&](uint64_t& ino) {
            struct stat pst{};
            if (path::resolve(pg, true, ph) != 0 || stat(ph, &pst) != 0)
              return false;
            ino = pst.st_ino;
            return true;
          };
          uint64_t ino = 0;
          if (bulk_parent ? bulk_parent->get(pg, ino, lookup) : lookup(ino)) {
            parent_ino = ino;
            record_inode_path(mnt.fsid, parent_ino, pg);
          }
        }"""),
    ("""      path::resolve(dir_guest, true, dir_host);
      uint64_t used = 0, count = 0;""",
     """      if ((e = path::resolve(dir_guest, true, dir_host))) { *out = Sys::fail(e); return true; }
      BulkParentLookup bulk_parent(dir_guest);
      uint64_t used = 0, count = 0;"""),
    ('1 /*NOFOLLOW*/ | (a[4] & 0x8 /*FSOPT_PACK_INVAL_ATTRS*/));',
     '1 /*NOFOLLOW*/ | (a[4] & 0x8 /*FSOPT_PACK_INVAL_ATTRS*/), -1, &bulk_parent);'),
])
for name, dest in [("bsd_bulk_parent.h","kernel"),("bulk_parent_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


p=src/"tests/host/bulk_attr_records_test.cpp"
if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
shutil.copyfile(here/p.name,p)
