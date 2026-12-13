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
