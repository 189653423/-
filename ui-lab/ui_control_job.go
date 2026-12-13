// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"fmt"
	"os"

	"github.com/blacktop/go-plist"
)

const uiControlJobLabel = "com.apple.chronod"

// Restore only the known WidgetKit dependency; do not invent a daemon
// definition or change its MachServices, executable, or other launch policy.
// A different firmware may not contain the job at all.
func ensureUIControlJob(cachePath string, jobs map[string]any) (bool, error) {
	find := func(table map[string]any) (string, map[string]any, error) {
		var key string
		var found map[string]any
		for k, value := range table {
			job, ok := value.(map[string]any)
			if !ok || job["Label"] != uiControlJobLabel {
				continue
			}
			if found != nil {
				return "", nil, fmt.Errorf("duplicate %s job", uiControlJobLabel)
			}
			key, found = k, job
		}
		return key, found, nil
	}
	key, job, err := find(jobs)
	if err != nil {
		return false, err
	}
	if job != nil {
		if job["RunAtLoad"] == true {
			return false, nil
		}
		job["RunAtLoad"] = true
		return true, nil
	}
	raw, err := os.ReadFile(cachePath + ".orig")
	if os.IsNotExist(err) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	var original map[string]any
	if _, err := plist.Unmarshal(raw, &original); err != nil {
		return false, fmt.Errorf("recover WidgetKit job from original cache: %w", err)
	}
	originalJobs, ok := original["LaunchDaemons"].(map[string]any)
	if !ok {
		return false, fmt.Errorf("original launchd cache has no LaunchDaemons")
	}
	key, job, err = find(originalJobs)
	if err != nil || job == nil {
		return false, err
	}
	if _, occupied := jobs[key]; occupied {
		return false, fmt.Errorf("cannot restore %s: cache key %s is occupied", uiControlJobLabel, key)
	}
	job["RunAtLoad"] = true
	jobs[key] = job
	return true, nil
}
