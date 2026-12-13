// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// A directory beside the destination ensures the backup rename is local to
// the same filesystem. Its entries are only the exact old app directories.
const uiStageBackupDir = ".idroid-staging-backups"

func stageBackupDirectory(dir string) (string, error) {
	p := filepath.Join(dir, uiStageBackupDir)
	st, err := os.Lstat(p)
	if os.IsNotExist(err) {
		return p, nil
	}
	if err != nil {
		return "", err
	}
	if !st.IsDir() {
		return "", fmt.Errorf("invalid app backup directory: %s", p)
	}
	return p, nil
}

// Repair interruption between saving the old app and installing the new one.
// A destination that exists means the new app was placed; otherwise restore
// the old app. Never remove any unrelated entry in Applications or staged apps.
func recoverStagedApps(dir string) error {
	backups, err := stageBackupDirectory(dir)
	if err != nil {
		return err
	}
	entries, err := os.ReadDir(backups)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	for _, entry := range entries {
		if !strings.HasSuffix(entry.Name(), ".app") || !entry.IsDir() {
			return fmt.Errorf("unexpected app backup: %s", entry.Name())
		}
		backup := filepath.Join(backups, entry.Name())
		dst := filepath.Join(dir, entry.Name())
		if st, err := os.Lstat(dst); os.IsNotExist(err) {
			if err := os.Rename(backup, dst); err != nil {
				return err
			}
		} else if err != nil {
			return err
		} else if !st.IsDir() {
			return fmt.Errorf("invalid restored app destination: %s", dst)
		} else if err := os.RemoveAll(backup); err != nil {
			return err
		}
	}
	return os.Remove(backups)
}

func moveReplace(src, dst string) error {
	return moveReplaceWithRename(src, dst, os.Rename)
}

func moveReplaceWithRename(src, dst string, rename func(string,string) error) error {
	st, err := os.Lstat(src)
	if err != nil {
		return err
	}
	if !st.IsDir() {
		return fmt.Errorf("staged app is not a directory: %s", src)
	}
	parent := filepath.Dir(dst)
	if err := os.MkdirAll(parent, 0o755); err != nil {
		return err
	}
	if err := recoverStagedApps(parent); err != nil {
		return err
	}
	old, err := os.Lstat(dst)
	if os.IsNotExist(err) {
		return rename(src, dst)
	}
	if err != nil {
		return err
	}
	if !old.IsDir() {
		return fmt.Errorf("existing app is not a directory: %s", dst)
	}
	backups := filepath.Join(parent, uiStageBackupDir)
	if err := os.Mkdir(backups, 0o700); err != nil {
		return err
	}
	backup := filepath.Join(backups, filepath.Base(dst))
	if err := rename(dst, backup); err != nil {
		_ = os.Remove(backups)
		return err
	}
	if err := rename(src, dst); err != nil {
		// If restoration itself fails, keep the backup for the next preparation.
		if restoreErr := rename(backup, dst); restoreErr != nil {
			return errors.Join(err, fmt.Errorf("restore previous app: %w", restoreErr))
		}
		_ = os.Remove(backups)
		return err
	}
	if err := os.RemoveAll(backup); err != nil {
		return err
	}
	return os.Remove(backups)
}
