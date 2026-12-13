// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func writeStageTestApp(t *testing.T, path, value string) {
	t.Helper()
	if err := os.MkdirAll(path, 0o755); err != nil { t.Fatal(err) }
	if err := os.WriteFile(filepath.Join(path,"Info.plist"),[]byte(value),0o644); err != nil { t.Fatal(err) }
}
func checkStageTestApp(t *testing.T,path,value string) {
	t.Helper()
	raw,err := os.ReadFile(filepath.Join(path,"Info.plist"))
	if err != nil || string(raw)!=value { t.Fatalf("%s: %q %v; want %q",path,raw,err,value) }
}

func TestUIStageReplacementPreservesOldAppOnFailure(t *testing.T) {
	root:=t.TempDir()
	src:=filepath.Join(root,"staged","Calculator.app")
	dst:=filepath.Join(root,"Applications","Calculator.app")
	writeStageTestApp(t,src,"new")
	writeStageTestApp(t,dst,"old")
	fail:=errors.New("injected replacement failure")
	err:=moveReplaceWithRename(src,dst,func(from,to string) error {
		if from==src { return fail }
		return os.Rename(from,to)
	})
	if !errors.Is(err,fail) { t.Fatalf("got %v",err) }
	checkStageTestApp(t,src,"new")
	checkStageTestApp(t,dst,"old")
	if err:=moveReplace(src,dst); err!=nil { t.Fatal(err) }
	checkStageTestApp(t,dst,"new")
	if _,err:=os.Lstat(src); !os.IsNotExist(err) { t.Fatalf("source not moved: %v",err) }
}

func TestUIStageRecoveryRestoresInterruptedApp(t *testing.T) {
	root:=t.TempDir()
	parent:=filepath.Join(root,"Applications")
	dst:=filepath.Join(parent,"Calculator.app")
	backup:=filepath.Join(parent,uiStageBackupDir,"Calculator.app")
	other:=filepath.Join(parent,"Preferences.app")
	writeStageTestApp(t,backup,"old")
	writeStageTestApp(t,other,"keep")
	if err:=stageSystemApps(root); err!=nil { t.Fatal(err) }
	checkStageTestApp(t,dst,"old")
	checkStageTestApp(t,other,"keep")
	if _,err:=os.Lstat(backup); !os.IsNotExist(err) { t.Fatalf("backup remains: %v",err) }
}

func TestUIStageRecoveryKeepsCompletedReplacement(t *testing.T) {
	root:=t.TempDir()
	parent:=filepath.Join(root,"Applications")
	dst:=filepath.Join(parent,"Calculator.app")
	backup:=filepath.Join(parent,uiStageBackupDir,"Calculator.app")
	writeStageTestApp(t,dst,"new")
	writeStageTestApp(t,backup,"old")
	if err:=stageSystemApps(root); err!=nil { t.Fatal(err) }
	checkStageTestApp(t,dst,"new")
	if _,err:=os.Lstat(backup); !os.IsNotExist(err) { t.Fatalf("backup remains: %v",err) }
}

func TestUIStageRecoveryAfterRollbackFailure(t *testing.T) {
	root:=t.TempDir()
	src:=filepath.Join(root,"staged","Calculator.app")
	parent:=filepath.Join(root,"Applications")
	dst:=filepath.Join(parent,"Calculator.app")
	backup:=filepath.Join(parent,uiStageBackupDir,"Calculator.app")
	writeStageTestApp(t,src,"new")
	writeStageTestApp(t,dst,"old")
	fail:=errors.New("injected rename failure")
	err:=moveReplaceWithRename(src,dst,func(from,to string) error {
		if from==src || from==backup { return fail }
		return os.Rename(from,to)
	})
	if !errors.Is(err,fail) { t.Fatalf("got %v",err) }
	checkStageTestApp(t,src,"new")
	checkStageTestApp(t,backup,"old")
	if err:=stageSystemApps(root); err!=nil { t.Fatal(err) }
	checkStageTestApp(t,dst,"old")
}

func TestUIStageRejectsInvalidCandidateWithoutRemovingOldApp(t *testing.T) {
	root:=t.TempDir()
	dst:=filepath.Join(root,"Applications","Calculator.app")
	writeStageTestApp(t,dst,"old")
	src:=filepath.Join(root,"missing.app")
	if err:=moveReplace(src,dst); !os.IsNotExist(err) { t.Fatalf("got %v",err) }
	checkStageTestApp(t,dst,"old")
	if err:=os.WriteFile(src,[]byte("not an app"),0o644); err!=nil { t.Fatal(err) }
	if err:=moveReplace(src,dst); err==nil { t.Fatal("accepted non-directory app") }
	checkStageTestApp(t,dst,"old")
}
