// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"bytes"
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"github.com/blacktop/go-plist"
)

func readUIPlist(t *testing.T, path string) map[string]any {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var out map[string]any
	if _, err := plist.Unmarshal(raw, &out); err != nil {
		t.Fatal(err)
	}
	return out
}

func TestUISettingsPreserveExistingValues(t *testing.T) {
	for _, format := range []int{plist.XMLFormat, plist.BinaryFormat} {
		t.Run(map[int]string{plist.XMLFormat: "xml", plist.BinaryFormat: "binary"}[format], func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "prefs.plist")
			existing := map[string]any{"Language": "ru-RU", "Locale": "ru_RU", "Theme": "dark", "Nested": map[string]any{"Enabled": true}}
			raw, err := plist.Marshal(existing, format)
			if err != nil { t.Fatal(err) }
			if err := os.WriteFile(path, raw, 0o644); err != nil { t.Fatal(err) }
			required := map[string]any{"SetupDone": true}
			defaults := map[string]any{"Language": "en-US", "Locale": "en_US"}
			if err := updateUIPreferences(path, required, defaults, nil); err != nil { t.Fatal(err) }
			want := existing
			want["SetupDone"] = true
			if got := readUIPlist(t, path); !reflect.DeepEqual(got, want) { t.Fatalf("got %#v want %#v", got, want) }
			old := time.Unix(1600000000, 0)
			if err := os.Chtimes(path, old, old); err != nil { t.Fatal(err) }
			if err := updateUIPreferences(path, required, defaults, nil); err != nil { t.Fatal(err) }
			if st, err := os.Stat(path); err != nil || !st.ModTime().Equal(old) { t.Fatalf("no-op rewrote plist: %v %v", st, err) }
		})
	}
}

func TestUILockScreenKeepsUnrelatedManagedSettings(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "com.apple.springboard.plist")
	if err := configureUILockScreen(dir, true); err != nil { t.Fatal(err) }
	if _, err := os.Stat(path); !os.IsNotExist(err) { t.Fatalf("unexpected file: %v", err) }
	if err := writePlist(path, map[string]any{"OtherPreference": "keep"}); err != nil { t.Fatal(err) }
	if err := configureUILockScreen(dir, false); err != nil { t.Fatal(err) }
	if got := readUIPlist(t,path); got["SBDontLockEver"] != true || got["OtherPreference"] != "keep" { t.Fatal(got) }
	if err := configureUILockScreen(dir, true); err != nil { t.Fatal(err) }
	if got := readUIPlist(t,path); !reflect.DeepEqual(got,map[string]any{"OtherPreference":"keep"}) { t.Fatal(got) }
}

func TestUIFramebufferPreservesManagedPreferences(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "private/var/Managed Preferences/mobile/.GlobalPreferences.plist")
	if err := ensureUIFramebuffer(root); err != nil { t.Fatal(err) }
	if got := readUIPlist(t,path); got["CAEnableDeepFramebuffer"] != false { t.Fatal(got) }
	if err := writePlist(path,map[string]any{"AppleLanguages":[]any{"ru"}, "CAEnableDeepFramebuffer":true}); err != nil { t.Fatal(err) }
	if err := ensureUIFramebuffer(root); err != nil { t.Fatal(err) }
	if got := readUIPlist(t,path); got["CAEnableDeepFramebuffer"] != true || !reflect.DeepEqual(got["AppleLanguages"],[]any{"ru"}) { t.Fatal(got) }
	if err := writePlist(path,map[string]any{"Theme":"dark"}); err != nil { t.Fatal(err) }
	if err := ensureUIFramebuffer(root); err != nil { t.Fatal(err) }
	if got := readUIPlist(t,path); got["CAEnableDeepFramebuffer"] != false || got["Theme"] != "dark" { t.Fatal(got) }
}

func TestUIMalformedPlistIsNotOverwritten(t *testing.T) {
	path := filepath.Join(t.TempDir(),"prefs.plist")
	for _, raw := range [][]byte{[]byte("not a plist"),[]byte("<?xml version=\"1.0\"?><plist version=\"1.0\"><array><string>x</string></array></plist>")} {
		if err := os.WriteFile(path,raw,0o644); err != nil { t.Fatal(err) }
		if err := updateUIPreferences(path,map[string]any{"New":true},nil,nil); err == nil { t.Fatal("bad plist accepted") }
		got,err := os.ReadFile(path)
		if err != nil || !bytes.Equal(raw,got) { t.Fatalf("data lost: %v",err) }
	}
}

func TestUIRequiredServicesRecoverOldOverrides(t *testing.T) {
	for _, watch := range []bool{false,true} {
		db := t.TempDir()
		path := filepath.Join(db,"disabled.plist")
		old := map[string]any{"com.example.unrelated":true,"com.apple.watchdogd":true}
		for _, label := range uiRequiredLaunchdLabels { old[label]=true }
		if err := writePlist(path,old); err != nil { t.Fatal(err) }
		if err := disableDaemons(db,watch); err != nil { t.Fatal(err) }
		got := readUIPlist(t,path)
		for _, label := range uiRequiredLaunchdLabels {
			if !launchdCoreKeepLabels[label] && !launchdEagerLabels[label] { t.Fatalf("unexpected UI dependency %s",label) }
			if !watch && got[label] == true { t.Fatalf("%s still disabled",label) }
		}
		if got["com.example.unrelated"] != true || got["com.apple.watchdogd"] != true { t.Fatal("unrelated override lost") }
		if watch && got["com.apple.SpringBoard"] != true { t.Fatal("phone override migration ran for watch") }
	}
}
