// Run from the repository root. Only startup arguments can configure a test.
package main

import (
	"embed"
	"encoding/json"
	"flag"
	"fmt"
	"io/fs"
	"log"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"sync"
	"time"
)

//go:embed dist/*
var assets embed.FS

type DropAnalysis struct {
	Missed      map[string]count `json:"nic_missed"`
	Queues      map[string]count `json:"rx_queue_drops"`
	Backlog     *count           `json:"host_backlog"`
	Netfilter   *count           `json:"host_netfilter"`
	Socket      *count           `json:"host_socket_rcvbuff"`
	Unknown     *count           `json:"host_unknown"`
	Reasons     map[string]count `json:"host_reasons"`
	Unavailable string           `json:"trace_unavailable,omitempty"`
}

type Trial struct {
	RunID       string          `json:"run_id,omitempty"`
	AppVersion  string          `json:"packetforge_version,omitempty"`
	Drops       *DropAnalysis   `json:"drop_analysis,omitempty"`
	Inventory   string          `json:"inventory_file,omitempty"`
	Version     json.RawMessage `json:"schema_version,omitempty"`
	TrialNumber int             `json:"trial,omitempty"`
	Delivered   []count         `json:"delivered,omitempty"`
	Offered     []count         `json:"offered,omitempty"`
	Sent        count           `json:"sent,omitempty"`
	Received    count           `json:"received,omitempty"`
	Loopback    bool            `json:"loopback"`
	Interfaces  []string        `json:"interfaces,omitempty"`
	Hardware    *struct {
		Samples int                `json:"samples"`
		Missed  int                `json:"missed"`
		PeakRAM float64            `json:"peak_ram_pct"`
		PeakCPU map[string]float64 `json:"peak_cpu_pct"`
	} `json:"hardware,omitempty"`
	Queue struct {
		Port     string `json:"port,omitempty"`
		Eligible bool   `json:"eligible"`
		RXQ      int    `json:"rxq"`
		Workers  int    `json:"workers"`
	} `json:"queue_validation"`
	Mode       string             `json:"mode"`
	Flows      int                `json:"flows"`
	TCP        int                `json:"tcp_mbps"`
	Wire       *float64           `json:"wire_gbps"`
	Load       *bool              `json:"load_met"`
	Validation *validation        `json:"xdp_validation,omitempty"`
	Arch       string             `json:"arch"`
	Profile    string             `json:"profile"`
	Engine     string             `json:"engine"`
	Seconds    int                `json:"seconds"`
	PPS        int                `json:"pps"`
	Time       float64            `json:"timestamp"`
	Gbps       *float64           `json:"gbps"`
	Mpps       *float64           `json:"mpps"`
	Loss       *float64           `json:"loss_pct"`
	CPU        map[string]float64 `json:"cpu_pct"`
	Sizes      map[string]int64   `json:"frame_counts"`
}
type server struct {
	sync.Mutex
	root   string
	args   []string
	cmd    *exec.Cmd
	status string
}

type runManifest struct {
	RunID      string                          `json:"run_id"`
	State      string                          `json:"state"`
	Failure    string                          `json:"failure"`
	Validation string                          `json:"validation"`
	Trials     []struct{ File, Status string } `json:"trials"`
}

func committed(path, id string) bool {
	b, err := os.ReadFile(filepath.Join(filepath.Dir(path), "manifest.json"))
	if os.IsNotExist(err) {
		return id == ""
	}
	var m runManifest
	if err != nil || json.Unmarshal(b, &m) != nil || id == "" || m.RunID != id || m.State != "completed" || m.Validation != "verified" {
		return false
	}
	for _, entry := range m.Trials {
		if entry.File == filepath.Base(path) && entry.Status == "completed" {
			return true
		}
	}
	return false
}

func (s *server) trials() []Trial {
	rows := []Trial{}
	filepath.WalkDir(s.root, func(path string, d fs.DirEntry, err error) error {
		if err != nil || !d.Type().IsRegular() || !strings.HasSuffix(path, ".json") {
			return nil
		}
		var t Trial
		b, e := os.ReadFile(path)
		if e == nil && json.Unmarshal(b, &t) == nil && t.accept(b) && committed(path, t.RunID) {
			if t.Mode == "" {
				t.Mode = "functional"
			}
			if t.Flows == 0 {
				t.Flows = 1
				if t.Profile == "multiple" {
					t.Flows = 8
				}
			}
			if t.Engine == "iperf3" && t.TCP == 0 {
				t.TCP = 10
			}
			t.Loopback = t.Loopback || slices.Contains(t.Interfaces, "lo")
			rows = append(rows, t)
		}
		return nil
	})
	sort.Slice(rows, func(i, j int) bool { return rows[i].Time < rows[j].Time })
	return rows
}
func (s *server) control(w http.ResponseWriter, r *http.Request) {
	s.Lock()
	defer s.Unlock()
	if r.Method != "POST" || r.Header.Get("X-PacketForge") != "1" || len(s.args) == 0 {
		http.Error(w, "Controls disabled", 403)
		return
	}
	if r.URL.Path == "/stop" {
		if s.cmd == nil {
			http.Error(w, "No active run", 409)
			return
		}
		if err := s.cmd.Process.Signal(os.Interrupt); err != nil {
			http.Error(w, err.Error(), 409)
			return
		}
		s.status = "Stopping"
		return
	}
	if s.cmd != nil {
		http.Error(w, "Already running", 409)
		return
	}
	dir := filepath.Join(s.root, time.Now().UTC().Format("20060102-150405.000000000"))
	args := append([]string{"benchmarks/runner.py", "run"}, s.args...)
	cmd := exec.Command("python3", append(args, "--output", dir)...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Start(); err != nil {
		http.Error(w, err.Error(), 500)
		return
	}
	s.cmd = cmd
	s.status = "Running"
	go func() {
		err := cmd.Wait()
		s.Lock()
		defer s.Unlock()
		s.cmd = nil
		if s.status == "Stopping" {
			s.status = "Stopped"
		} else if err != nil {
			s.status = "Failed"
			log.Print(err)
		} else {
			s.status = "Complete"
		}
	}()
}
func (s *server) state(w http.ResponseWriter, r *http.Request) {
	rows, smoke := []Trial{}, []Trial{}
	for _, t := range s.trials() {
		if t.Loopback {
			smoke = append(smoke, t)
		} else {
			rows = append(rows, t)
		}
	}
	s.Lock()
	defer s.Unlock()
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]any{"version": version, "commit": revision, "rows": rows, "smoke_rows": smoke, "status": s.status, "enabled": len(s.args) > 0, "target": strings.Join(s.args, " ")})
}
func (s *server) metrics(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/plain; version=0.0.4")
	latest := map[string]Trial{}
	for _, t := range s.trials() {
		labels := fmt.Sprintf("arch=%q,profile=%q,engine=%q,seconds=\"%d\",pps=\"%d\"", t.Arch, t.Profile, t.Engine, t.Seconds, t.PPS)
		labels += fmt.Sprintf(",mode=%q,flows=\"%d\",tcp_mbps=\"%d\"", t.Mode, t.Flows, t.TCP)
		labels += fmt.Sprintf(",rxq=\"%d\",workers=\"%d\"", t.Queue.RXQ, t.Queue.Workers)
		labels += fmt.Sprintf(`,loopback="%t"`, t.Loopback)
		latest[labels] = t
	}
	for labels, t := range latest {
		prefix := "packetforge_"
		if t.Loopback {
			prefix += "smoke_"
		}
		for k, v := range map[string]*float64{"wire_gbps": t.Wire, "gbps": t.Gbps, "mpps": t.Mpps, "loss_percent": t.Loss, "trial_timestamp_seconds": &t.Time} {
			if v != nil {
				fmt.Fprintf(w, prefix+"%s{%s} %g\n", k, labels, *v)
			}
		}
		for core, v := range t.CPU {
			fmt.Fprintf(w, prefix+"cpu_percent{%s,core=%q} %g\n", labels, core, v)
		}
		for size, v := range t.Sizes {
			fmt.Fprintf(w, prefix+"frames{%s,size=%q} %d\n", labels, size, v)
		}
	}
}

// Only publish recent, in-progress hardware samples, never trial scores.
func (s *server) live(w http.ResponseWriter, r *http.Request) {
	newest := time.Now().Add(-3 * time.Second)
	data := []byte("null")
	filepath.WalkDir(s.root, func(path string, d fs.DirEntry, err error) error {
		if err != nil || d.Name() != "hardware.live" || !d.Type().IsRegular() {
			return nil
		}
		info, err := d.Info()
		if err == nil && info.ModTime().After(newest) {
			if b, err := os.ReadFile(path); err == nil && json.Valid(b) {
				newest, data = info.ModTime(), b
			}
		}
		return nil
	})
	w.Header().Set("Content-Type", "application/json")
	w.Write(data)
}

var version = "development"
var revision = "unknown"

func main() {
	if len(os.Args) == 2 && (os.Args[1] == "--version" || os.Args[1] == "version") {
		fmt.Printf("PacketForge v%s (%s)\n", version, revision)
		return
	}
	root := flag.String("results", "results", "directory of benchmark trials")
	port := flag.Int("port", 8787, "loopback port")
	flag.Parse()
	s := &server{root: *root, args: flag.Args(), status: "Idle"}
	mux := http.NewServeMux()
	mux.HandleFunc("/api", s.state)
	mux.HandleFunc("/live", s.live)
	mux.HandleFunc("/start", s.control)
	mux.HandleFunc("/stop", s.control)
	mux.HandleFunc("/metrics", s.metrics)
	files, _ := fs.Sub(assets, "dist")
	mux.Handle("/", http.FileServer(http.FS(files)))
	addr := fmt.Sprintf("127.0.0.1:%d", *port)
	log.Print("http://", addr)
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != addr && r.Host != fmt.Sprintf("localhost:%d", *port) {
			http.Error(w, "Local access only", 403)
			return
		}
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Cache-Control", "no-store")
		mux.ServeHTTP(w, r)
	})
	log.Fatal(http.ListenAndServe(addr, handler))
}
