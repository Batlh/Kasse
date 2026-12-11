package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func TestDuplicateSavePreservesEarlierSnapshot(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	a, b, c := synthetic("earlier"), synthetic("latest"), synthetic("next distinct")
	for _, snapshot := range [][]byte{a, b, b, b} {
		if err := writeState(snapshot); err != nil {
			t.Fatal(err)
		}
	}
	got, err := os.ReadFile(backupPath())
	if err != nil || !bytes.Equal(got, a) {
		t.Fatalf("duplicate save replaced distinct backup: %s, %v", got, err)
	}
	if err := os.WriteFile(dataPath, []byte("broken"), 0600); err != nil {
		t.Fatal(err)
	}
	recovered, err := readState()
	if err != nil || !bytes.Equal(recovered, a) {
		t.Fatalf("backup recovery not earlier: %s %v", recovered, err)
	}
	if err := writeState(c); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(backupPath()); err != nil || !bytes.Equal(got, a) {
		t.Fatalf("recovery clobbered earlier snapshot: %s %v", got, err)
	}
	if err := writeState(b); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(backupPath()); err != nil || !bytes.Equal(got, c) {
		t.Fatalf("distinct save didn't rotate: %s %v", got, err)
	}
}

func TestDuplicateSaveWithNoBackup(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	a := synthetic("only snapshot")
	if err := writeState(a); err != nil {
		t.Fatal(err)
	}
	if err := writeState(a); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(backupPath()); err != nil || !bytes.Equal(got, a) {
		t.Fatalf("retry should create missing redundancy: %s %v", got, err)
	}
	if err := os.WriteFile(backupPath(), []byte("broken"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := writeState(a); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(backupPath()); err != nil || !bytes.Equal(got, a) {
		t.Fatalf("retry should repair invalid backup: %s %v", got, err)
	}
	if got, err := readState(); err != nil || !bytes.Equal(got, a) {
		t.Fatalf("retry state lost: %s %v", got, err)
	}
}
