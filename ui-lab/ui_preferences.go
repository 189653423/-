// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"fmt"
	"os"
	"path/filepath"
	"reflect"

	"github.com/blacktop/go-plist"
)

// Existing upstream core/eager UI dependencies only. Do not enable services
// that the firmware does not carry, or reintroduce hardware crash loops.
var uiRequiredLaunchdLabels = []string{
	"com.apple.SpringBoard",
	"com.apple.backboardd",
	"com.apple.runningboardd",
	"com.apple.lsd",
	"com.apple.iconservices.iconservicesagent",
	"com.apple.pluginkit.pkd",
	"com.apple.fonts.fontservicesd",
	"com.apple.cfprefsd.xpc.daemon.system",
	"com.apple.notifyd",
	"com.apple.distnoted.xpc.daemon",
	"com.apple.chronod",
}

// Keep unrelated settings, including unknown nested values and user language.
// Defaults only fill missing keys; required values are explicit. A broken
// plist is an error, never a reason to overwrite user data.
func updateUIPreferences(path string, required, defaults map[string]any, remove []string) error {
	doc := map[string]any{}
	raw, err := os.ReadFile(path)
	if err == nil {
		if _, err := plist.Unmarshal(raw, &doc); err != nil {
			return fmt.Errorf("read UI preferences %s: %w", path, err)
		}
		if doc == nil {
			return fmt.Errorf("UI preferences %s: not a dictionary", path)
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	changed := false
	for k, v := range defaults {
		if _, ok := doc[k]; !ok {
			doc[k] = v
			changed = true
		}
	}
	for k, v := range required {
		if old, ok := doc[k]; !ok || !reflect.DeepEqual(old, v) {
			doc[k] = v
			changed = true
		}
	}
	for _, k := range remove {
		if _, ok := doc[k]; ok {
			delete(doc, k)
			changed = true
		}
	}
	if !changed {
		return nil
	}
	out, err := plist.Marshal(doc, plist.BinaryFormat)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return writeFileAtomic(path, out)
}

func configureUILockScreen(managed string, lockscreen bool) error {
	path := filepath.Join(managed, "com.apple.springboard.plist")
	if lockscreen {
		return updateUIPreferences(path, nil, nil, []string{"SBDontLockEver"})
	}
	return updateUIPreferences(path, map[string]any{"SBDontLockEver": true}, nil, nil)
}

// Preserve an existing explicit graphics preference. For old roots without
// this key use precisely the existing compatibility default, not a new quality
// setting; do not touch the renderer or graphics patches.
func ensureUIFramebuffer(root string) error {
	path := filepath.Join(root, "private/var/Managed Preferences/mobile/.GlobalPreferences.plist")
	return updateUIPreferences(path, nil, map[string]any{"CAEnableDeepFramebuffer": false}, nil)
}
