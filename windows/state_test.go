package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func synthetic(name string) []byte {
	b, _ := json.Marshal(map[string]interface{}{"v": 1, "eventName": name, "setupDone": true, "createdAt": 1, "startCash": map[string]int{"100": 20}, "articles": []interface{}{}, "log": []interface{}{}, "cart": []interface{}{}, "costs": []interface{}{}, "nextId": 1})
	return b
}
func stateRequest(h http.Handler, method, data string) *httptest.ResponseRecorder {
	q := httptest.NewRequest(method, "http://127.0.0.1:47650/api/state", strings.NewReader(data))
	q.Header.Set("X-Kasse-Token", token)
	w := httptest.NewRecorder()
	h.ServeHTTP(w, q)
	return w
}
func TestStoreRoundTripAndRecovery(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	token = "test-only"
	h := handler()
	a, b := synthetic("Käßé – erster Stand"), synthetic("zweiter Stand")
	if w := stateRequest(h, "GET", ""); w.Code != 204 {
		t.Fatalf("Empty: %d", w.Code)
	}
	for _, v := range [][]byte{a, b} {
		if w := stateRequest(h, "POST", string(v)); w.Code != 200 {
			t.Fatalf("Save: %d %s", w.Code, w.Body.String())
		}
	}
	if w := stateRequest(h, "GET", ""); w.Code != 200 || w.Body.String() != string(b) {
		t.Fatalf("round trip: %d %s", w.Code, w.Body.String())
	}
	bak := filepath.Join(filepath.Dir(dataPath), "Kasse-Daten.bak.json")
	old, err := os.ReadFile(bak)
	if err != nil || string(old) != string(a) {
		t.Fatalf("backup is not previous complete snapshot: %v", err)
	}
	if err := os.WriteFile(dataPath, []byte("{truncated"), 0600); err != nil {
		t.Fatal(err)
	}
	if w := stateRequest(h, "GET", ""); w.Code != 200 || w.Body.String() != string(a) {
		t.Fatalf("corrupt main did not recover previous valid snapshot: %d %s", w.Code, w.Body.String())
	}
}
func TestStoreUnreadableNotEmpty(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	token = "test-only"
	h := handler()
	if err := os.WriteFile(dataPath, []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	if w := stateRequest(h, "GET", ""); w.Code != 500 {
		t.Fatalf("unusable existing state must not be treated as an empty event: %d", w.Code)
	}
}

func TestSaveAfterRecoveryPreservesGoodBackup(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	a, b, c := synthetic("first"), synthetic("second"), synthetic("third")
	for _, s := range [][]byte{a, b} {
		if err := writeState(s); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(dataPath, []byte("broken"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := writeState([]byte("{}")); err == nil {
		t.Fatal("invalid snapshot accepted")
	}
	if err := writeState(c); err != nil {
		t.Fatal(err)
	}
	got, err := readState()
	if err != nil || string(got) != string(c) {
		t.Fatalf("post recovery save: %s %v", got, err)
	}
	old, err := os.ReadFile(backupPath())
	if err != nil || string(old) != string(a) {
		t.Fatalf("good backup overwritten by corrupt main: %s %v", old, err)
	}
}

func TestFailedBackupPublicationDoesNotReplaceMain(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	a, b := synthetic("first"), synthetic("second")
	if err := writeState(a); err != nil {
		t.Fatal(err)
	}
	// A directory at the backup path prevents atomic publication without
	// modifying any real files or using platform-specific permission tricks.
	if err := os.Mkdir(backupPath(), 0700); err != nil {
		t.Fatal(err)
	}
	if err := writeState(b); err == nil {
		t.Fatal("unexpected successful publication")
	}
	got, err := readState()
	if err != nil || string(got) != string(a) {
		t.Fatalf("main changed despite failed backup publication: %s %v", got, err)
	}
}

func TestExplicitRestoreDoesNotTouchBackup(t *testing.T) {
	dataPath = filepath.Join(t.TempDir(), "Kasse-Daten.json")
	token = "test-only"
	h := handler()
	a, b := synthetic("good existing"), synthetic("export")
	bak := backupPath()
	if err := os.WriteFile(dataPath, []byte("broken-main"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(bak, []byte("broken-backup"), 0600); err != nil {
		t.Fatal(err)
	}
	request := func(data []byte) int {
		q := httptest.NewRequest("POST", "http://127.0.0.1:47650/api/restore", strings.NewReader(string(data)))
		q.Header.Set("X-Kasse-Token", token)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, q)
		return w.Code
	}
	if request([]byte("{}")) != 400 {
		t.Fatal("invalid export accepted")
	}
	if old, _ := os.ReadFile(dataPath); string(old) != "broken-main" {
		t.Fatal("invalid restore modified primary")
	}
	if err := os.WriteFile(bak, a, 0600); err != nil {
		t.Fatal(err)
	}
	if request(b) != 409 {
		t.Fatal("newly readable backup ignored")
	}
	if old, _ := os.ReadFile(bak); string(old) != string(a) {
		t.Fatal("valid backup modified")
	}
	if err := os.WriteFile(bak, []byte("broken-backup"), 0600); err != nil {
		t.Fatal(err)
	}
	if request(b) != 200 {
		t.Fatal("valid explicit restore failed")
	}
	if old, _ := os.ReadFile(bak); string(old) != "broken-backup" {
		t.Fatal("backup modified during restore")
	}
	if got, err := readState(); err != nil || string(got) != string(b) {
		t.Fatal("restored export not readable")
	}
	if request(a) != 409 {
		t.Fatal("newly readable primary overwritten")
	}
}
