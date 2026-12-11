// Windows-Programm der Kasse: kleiner lokaler Server plus App-Fenster.
// Die Daten liegen in "Kasse-Daten.json" direkt neben dem Programm.
package main

import (
	"bytes"
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

//go:embed index.html
var assets embed.FS

var (
	// Build-Variante, gesetzt mit -ldflags "-X main.variant=qa". Die QA-Fassung nutzt
	// eigenen Port, eigene Datendatei und eigenes Fensterprofil, damit sie nie eine
	// laufende echte Kasse oder deren Daten erwischt.
	variant  string
	port     = 47650
	dataName = "Kasse-Daten.json"
	appDir   = "Kasse"
)

func init() {
	if variant == "qa" {
		port, dataName, appDir = 47651, "Kasse-QA-Daten.json", "Kasse-QA"
	}
}

var (
	mu       sync.Mutex
	dataPath string
	token    string
	lastSeen = time.Now()
	closing  bool
)

// Match the shared UI's required snapshot fields. Extra fields (including all
// transaction metadata) are retained byte-for-byte instead of reserializing.
func stateValid(body []byte) bool {
	var state struct {
		Version   float64                    `json:"v"`
		Articles  []json.RawMessage          `json:"articles"`
		Log       []json.RawMessage          `json:"log"`
		StartCash map[string]json.RawMessage `json:"startCash"`
		NextID    *float64                   `json:"nextId"`
	}
	return json.Unmarshal(body, &state) == nil && state.Version == 1 &&
		state.Articles != nil && state.Log != nil && state.StartCash != nil && state.NextID != nil
}

func backupPath() string {
	return strings.TrimSuffix(dataPath, ".json") + ".bak.json"
}

// Write in the same directory, flush and close, then replace. Never remove
// an existing good snapshot just to make a rename succeed.
func publishState(path string, body []byte) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".kasse-*.tmp")
	if err != nil {
		return err
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if _, err = f.Write(body); err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func writeState(body []byte) error {
	mu.Lock()
	defer mu.Unlock()
	if !stateValid(body) {
		return fmt.Errorf("ungültiger Kassenstand")
	}
	// Preserve a good main before replacing it. A damaged main is NOT allowed
	// to overwrite our last known good backup.
	if old, err := os.ReadFile(dataPath); err == nil {
		if stateValid(old) {
			// A byte-identical retry must not rotate away an earlier valid
			// snapshot. Without a valid backup, proceed normally to create one.
			if bytes.Equal(old, body) {
				if bak, err := os.ReadFile(backupPath()); err == nil && stateValid(bak) {
					return nil
				}
			}
			if err := publishState(backupPath(), old); err != nil {
				return err
			}
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	return publishState(dataPath, body)
}

// Explicit recovery is only allowed when neither snapshot has become readable.
// It leaves the internal backup untouched, even if the primary write fails.
func restoreState(body []byte) error {
	mu.Lock()
	defer mu.Unlock()
	if !stateValid(body) {
		return fmt.Errorf("ungültiger Kassenstand")
	}
	for _, path := range []string{dataPath, backupPath()} {
		old, err := os.ReadFile(path)
		if err == nil {
			if stateValid(old) {
				return fmt.Errorf("Kassenstand wieder lesbar; bitte erneut laden")
			}
		} else if !os.IsNotExist(err) {
			return err
		}
	}
	return publishState(dataPath, body)
}

func readState() ([]byte, error) {
	mu.Lock()
	defer mu.Unlock()
	var problem error
	for _, p := range []string{dataPath, backupPath()} {
		b, err := os.ReadFile(p)
		if os.IsNotExist(err) {
			continue
		}
		if err == nil && stateValid(b) {
			return b, nil
		}
		problem = fmt.Errorf("Kassenstand konnte nicht gelesen werden")
	}
	return nil, problem
}

func hostOK(r *http.Request) bool {
	h, _, err := net.SplitHostPort(r.Host)
	return err == nil && (h == "127.0.0.1" || h == "localhost")
}

func handler() http.Handler {
	page, _ := assets.ReadFile("index.html")
	boot, _ := json.Marshal(map[string]string{"token": token})
	page = bytes.Replace(page, []byte("/*__BOOT__*/"), []byte("window.KASSE_DESKTOP="+string(boot)+";"), 1)

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		mu.Lock()
		closing, lastSeen = false, time.Now()
		mu.Unlock()
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Write(page)
	})
	mux.HandleFunc("/api/state", func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodGet:
			b, err := readState()
			if err != nil {
				http.Error(w, "Kassenstand konnte nicht gelesen werden", http.StatusInternalServerError)
				return
			}
			if b == nil {
				w.WriteHeader(http.StatusNoContent)
				return
			}
			w.Header().Set("Content-Type", "application/json")
			w.Write(b)
		case http.MethodPost:
			body, err := io.ReadAll(io.LimitReader(r.Body, (64<<20)+1))
			if err != nil || len(body) > 64<<20 || !stateValid(body) {
				http.Error(w, "ungültig", http.StatusBadRequest)
				return
			}
			if err := writeState(body); err != nil {
				http.Error(w, err.Error(), http.StatusInternalServerError)
			}
		default:
			w.WriteHeader(http.StatusMethodNotAllowed)
		}
	})
	mux.HandleFunc("/api/restore", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			w.WriteHeader(http.StatusMethodNotAllowed)
			return
		}
		body, err := io.ReadAll(io.LimitReader(r.Body, (64<<20)+1))
		if err != nil || len(body) > 64<<20 || !stateValid(body) {
			http.Error(w, "ungültig", http.StatusBadRequest)
			return
		}
		if err := restoreState(body); err != nil {
			http.Error(w, "Wiederherstellung nicht möglich", http.StatusConflict)
		}
	})
	mux.HandleFunc("/api/ping", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		closing, lastSeen = false, time.Now()
		mu.Unlock()
	})
	mux.HandleFunc("/api/closing", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		closing, lastSeen = true, time.Now()
		mu.Unlock()
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !hostOK(r) {
			http.Error(w, "nicht erlaubt", http.StatusForbidden)
			return
		}
		if strings.HasPrefix(r.URL.Path, "/api/") {
			t := r.Header.Get("X-Kasse-Token")
			if t == "" {
				t = r.URL.Query().Get("t")
			}
			if t != token {
				http.Error(w, "nicht erlaubt", http.StatusForbidden)
				return
			}
		}
		mux.ServeHTTP(w, r)
	})
}

// Beendet das Programm, sobald das Fenster geschlossen wurde.
func watchClose() {
	for range time.Tick(time.Second) {
		mu.Lock()
		c, seen := closing, lastSeen
		mu.Unlock()
		if c && time.Since(seen) > 6*time.Second {
			os.Exit(0)
		}
	}
}

func dataLocation() string {
	if v := os.Getenv("KASSE_DATA"); v != "" {
		return v
	}
	exe, err := os.Executable()
	if err == nil {
		dir := filepath.Dir(exe)
		probe := filepath.Join(dir, ".kasse-test")
		if f, e := os.Create(probe); e == nil {
			f.Close()
			os.Remove(probe)
			return filepath.Join(dir, dataName)
		}
	}
	base, err := os.UserConfigDir()
	if err != nil {
		base = os.TempDir()
	}
	dir := filepath.Join(base, appDir)
	os.MkdirAll(dir, 0o755)
	return filepath.Join(dir, dataName)
}

func main() {
	url := fmt.Sprintf("http://127.0.0.1:%d/", port)
	ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		// Läuft schon: nur das Fenster wieder öffnen.
		if c, e := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", port), time.Second); e == nil {
			c.Close()
			openWindow(url)
			return
		}
		showError("Kasse konnte nicht starten:\n" + err.Error())
		os.Exit(1)
	}
	dataPath = dataLocation()
	b := make([]byte, 16)
	rand.Read(b)
	token = hex.EncodeToString(b)
	go watchClose()
	openWindow(url)
	if err := http.Serve(ln, handler()); err != nil {
		showError("Kasse wurde beendet:\n" + err.Error())
	}
}
