// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"
)

func TestUIControlJobRecoversCurrentStampCache(t *testing.T) {
	for _, missing := range []bool{false,true} {
		root := t.TempDir()
		path := filepath.Join(root,"System/Library/xpc/launchd.plist")
		if err:=os.MkdirAll(filepath.Dir(path),0o755);err!=nil { t.Fatal(err) }
		const key = "/System/Library/LaunchDaemons/com.apple.chronod.plist"
		const other = "/System/Library/LaunchDaemons/com.example.other.plist"
		chronod := map[string]any{"Label":uiControlJobLabel,"RunAtLoad":true,"Program":"/usr/libexec/chronod","MachServices":map[string]any{"com.apple.chronoservices":true},"KeepAlive":true}
		unrelated := map[string]any{"Label":"com.example.other","RunAtLoad":false}
		if err:=writePlist(path+".orig",map[string]any{"LaunchDaemons":map[string]any{key:chronod,other:unrelated}});err!=nil { t.Fatal(err) }
		active := map[string]any{other:unrelated}
		if !missing {
			broken := map[string]any{}
			for k,v:=range chronod { broken[k]=v }
			delete(broken,"RunAtLoad")
			active[key]=broken
		}
		if err:=writePlist(path,map[string]any{"LaunchDaemons":active,"AppExtensions":map[string]any{"widget.appex":"keep"}});err!=nil { t.Fatal(err) }
		if err:=os.WriteFile(filepath.Join(filepath.Dir(path),".launchd.pruned"),[]byte(launchdPruneVersion),0o644);err!=nil { t.Fatal(err) }
		if err:=pruneLaunchdCache(root);err!=nil { t.Fatal(err) }
		if err:=ensureOwnJobs(root);err!=nil { t.Fatal(err) }
		got := readUIPlist(t,path)
		jobs := got["LaunchDaemons"].(map[string]any)
		if !reflect.DeepEqual(jobs[key],chronod) || !reflect.DeepEqual(jobs[other],unrelated) { t.Fatalf("jobs changed unexpectedly: %#v",jobs) }
		if got["AppExtensions"].(map[string]any)["widget.appex"]!="keep" { t.Fatal("widget extension lost") }
		old:=time.Unix(1600000000,0)
		if err:=os.Chtimes(path,old,old);err!=nil { t.Fatal(err) }
		if err:=ensureOwnJobs(root);err!=nil { t.Fatal(err) }
		if st,err:=os.Stat(path);err!=nil || !st.ModTime().Equal(old) { t.Fatal("already repaired cache rewritten") }
	}
}

func TestUIControlJobDoesNotInventMissingService(t *testing.T) {
	path := filepath.Join(t.TempDir(),"launchd.plist")
	jobs := map[string]any{"other":map[string]any{"Label":"other"}}
	if changed,err:=ensureUIControlJob(path,jobs);err!=nil || changed { t.Fatalf("changed=%t err=%v",changed,err) }
	if err:=writePlist(path+".orig",map[string]any{"LaunchDaemons":map[string]any{}});err!=nil { t.Fatal(err) }
	if changed,err:=ensureUIControlJob(path,jobs);err!=nil || changed { t.Fatalf("changed=%t err=%v",changed,err) }
	if len(jobs)!=1 { t.Fatal(jobs) }
}
