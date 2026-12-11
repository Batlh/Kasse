package main

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

// Purely synthetic publication with one ordered writer and multiple readers.
// No claim about two independent app processes writing the same live event.
func TestOrderedSnapshotsAndConcurrentReaders(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	const count = 41
	known := make(map[string]bool)
	seq := make([][]byte, count)
	for i := range seq {
		seq[i] = synthetic(fmt.Sprintf("Synthetic snapshot %02d", i))
		known[string(seq[i])] = true
	}
	if err := writeState(seq[0]); err != nil {
		t.Fatal(err)
	}
	done := make(chan struct{})
	errors := make(chan error, 4)
	var readers sync.WaitGroup
	for i := 0; i < 4; i++ {
		readers.Add(1)
		go func() {
			defer readers.Done()
			for {
				select {
				case <-done:
					return
				default:
				}
				b, err := readState()
				if err != nil || !known[string(b)] {
					errors <- fmt.Errorf("reader saw incomplete/unknown snapshot: %v", err)
					return
				}
			}
		}()
	}
	var writeErr error
	for _, b := range seq[1:] {
		if writeErr = writeState(b); writeErr != nil {
			break
		}
	}
	close(done)
	readers.Wait()
	close(errors)
	for err := range errors {
		t.Error(err)
	}
	if writeErr != nil {
		t.Fatal(writeErr)
	}
	for _, check := range []struct {
		path string
		want []byte
	}{{dataPath, seq[count-1]}, {backupPath(), seq[count-2]}} {
		got, err := os.ReadFile(check.path)
		if err != nil || !bytes.Equal(got, check.want) {
			t.Fatalf("wrong final publication %s: %v", filepath.Base(check.path), err)
		}
	}
	orphans, err := filepath.Glob(filepath.Join(filepath.Dir(dataPath), ".kasse-*.tmp"))
	if err != nil || len(orphans) > 0 {
		t.Fatalf("normal publications left temporary files: %v %v", orphans, err)
	}
}

func TestOrphanTemporaryIsNotRecoverySource(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	a, b := synthetic("last good"), synthetic("latest good")
	if err := writeState(a); err != nil {
		t.Fatal(err)
	}
	if err := writeState(b); err != nil {
		t.Fatal(err)
	}
	// Simulate a leftover unpublished temporary in the same directory.
	orphan := filepath.Join(filepath.Dir(dataPath), ".kasse-unpublished.tmp")
	if err := os.WriteFile(orphan, synthetic("unpublished"), 0600); err != nil {
		t.Fatal(err)
	}
	got, err := readState()
	if err != nil || !bytes.Equal(got, b) {
		t.Fatalf("unpublished temporary displaced valid state: %v", err)
	}
	if err := os.WriteFile(dataPath, []byte("fixture damaged only"), 0600); err != nil {
		t.Fatal(err)
	}
	got, err = readState()
	if err != nil || !bytes.Equal(got, a) {
		t.Fatalf("unpublished temporary displaced backup: %v", err)
	}
	if err := os.WriteFile(backupPath(), []byte("fixture backup damaged only"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := readState(); err == nil {
		t.Fatal("unpublished temporary treated as committed recovery")
	}
	if bytes, err := os.ReadFile(orphan); err != nil || string(bytes) != string(synthetic("unpublished")) {
		t.Fatalf("temporary evidence unexpectedly modified: %v", err)
	}
}
