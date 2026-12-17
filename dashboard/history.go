package main

import (
	"bufio"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

func regular(path string, limit int64) bool {
	info, err := os.Lstat(path)
	return err == nil && info.Mode().IsRegular() && info.Size() <= limit
}

// Never open a path supplied by an HTTP client or a trial document.
func (s *server) history(w http.ResponseWriter, r *http.Request) {
	for _, t := range s.trials() {
		if r.URL.Query().Get("id") != t.ID {
			continue
		}
		var inventory json.RawMessage
		dir := filepath.Join(filepath.Dir(t.path), "metadata")
		file := filepath.Join(dir, "inventory.json")
		if info, err := os.Lstat(dir); err == nil && info.IsDir() && regular(file, 4<<20) {
			if b, err := os.ReadFile(file); err == nil && json.Valid(b) {
				inventory = b
			}
		}
		samples := []json.RawMessage{}
		timeline := strings.TrimSuffix(t.path, ".json") + ".jsonl"
		if regular(timeline, 256<<20) {
			if f, err := os.Open(timeline); err == nil {
				defer f.Close()
				scanner := bufio.NewScanner(f)
				scanner.Buffer(nil, 8<<20)
				for scanner.Scan() {
					var sample struct {
						Time       float64  `json:"elapsed_s"`
						Window     float64  `json:"window_s"`
						RAM        *float64 `json:"ram_pct_end"`
						Collection float64  `json:"collection_s"`
					}
					if json.Unmarshal(scanner.Bytes(), &sample) == nil && sample.Window > 0 {
						b, _ := json.Marshal(sample)
						samples = append(samples, b)
					}
				}
			}
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"inventory": inventory, "samples": samples})
		return
	}
	http.NotFound(w, r)
}
