// Run from the repository root. Only startup arguments can configure a test.
package main

import (
	"crypto/sha256"
	"embed"
	"encoding/json"
	"flag"
	"fmt"
	"io/fs"
	"log"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
)

//go:embed dist/*
var assets embed.FS

type DropAnalysis struct {
	Driver      map[string]count `json:"driver_drops"`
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
	Environment string      `json:"environment"`
	NetworkPath string      `json:"network_path,omitempty"`
	Stream      int         `json:"stream_mbps,omitempty"`
	Budget      int         `json:"budget_mbps,omitempty"`
	Ceiling     *int        `json:"configured_ceiling_mbps,omitempty"`
	Proof       *cloudProof `json:"cloud_proof,omitempty"`
	path        string
	ID          string             `json:"id"`
	Fingerprint string             `json:"fingerprint"`
	Monitoring  string             `json:"monitoring"`
	NIC         map[string]float64 `json:"nic_per_s"`
	Soft        map[string]float64 `json:"softirq_pct"`
	IRQ         map[string]float64 `json:"irq_pct"`
	Interrupts  map[string]count   `json:"interrupts"`
	QueueRate   map[string]float64 `json:"queue_pps"`
	Latency     *float64           `json:"latency_us"`
	RTT         *float64           `json:"tcp_rtt_us"`
	Watts       *float64           `json:"package_watts"`
	RAM         *float64           `json:"ram_pct_end"`
	RunID       string             `json:"run_id,omitempty"`
	AppVersion  string             `json:"packetforge_version,omitempty"`
	Drops       *DropAnalysis      `json:"drop_analysis,omitempty"`
	Inventory   string             `json:"inventory_file,omitempty"`
	Version     json.RawMessage    `json:"schema_version,omitempty"`
	TrialNumber int                `json:"trial,omitempty"`
	Delivered   []count            `json:"delivered,omitempty"`
	Offered     []count            `json:"offered,omitempty"`
	Sent        count              `json:"sent,omitempty"`
	Received    count              `json:"received,omitempty"`
	Loopback    bool               `json:"loopback"`
	Interfaces  []string           `json:"interfaces,omitempty"`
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
	Environment string                          `json:"environment"`
	RunID       string                          `json:"run_id"`
	State       string                          `json:"state"`
	Failure     string                          `json:"failure"`
	Validation  string                          `json:"validation"`
	Trials      []struct{ File, Status string } `json:"trials"`
}

func committed(path, id, environment string) bool {
	file := filepath.Join(filepath.Dir(path), "manifest.json")
	if _, err := os.Lstat(file); os.IsNotExist(err) {
		return id == ""
	}
	if !regular(file, 4<<20) {
		return false
	}
	b, err := os.ReadFile(file)
	if os.IsNotExist(err) {
		return id == ""
	}
	var m runManifest
	if err != nil || json.Unmarshal(b, &m) != nil || id == "" || m.RunID != id || (m.Environment != "" && m.Environment != environment) || m.State != "completed" || m.Validation != "verified" {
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
	rows, _ := s.discover()
	return rows
}
func (s *server) discover() ([]Trial, map[string]int) {
	issues := map[string]int{}
	rows := []Trial{}
	filepath.WalkDir(s.root, func(path string, d fs.DirEntry, err error) error {
		if err != nil || !d.Type().IsRegular() || !strings.HasSuffix(path, ".json") {
			return nil
		}
		if filepath.Base(filepath.Dir(path)) == "metadata" || d.Name() == "capacity.json" || d.Name() == "summary.json" {
			return nil
		}
		if !regular(path, 32<<20) {
			issues["oversized"]++
			return nil
		}
		var t Trial
		b, e := os.ReadFile(path)
		if d.Name() == "manifest.json" {
			var m runManifest
			if json.Unmarshal(b, &m) != nil {
				issues["invalid manifest"]++
			} else if m.State != "completed" {
				issues[m.State]++
			}
			return nil
		}
		if e != nil || json.Unmarshal(b, &t) != nil {
			issues["corrupt"]++
			return nil
		}
		if t.Version == nil {
			issues["legacy · unverified"]++
			return nil
		}
		if !t.accept(b) {
			issues["invalid or inconclusive trial"]++
			return nil
		}
		if committed(path, t.RunID, t.Environment) {
			t.path = path
			t.ID = fmt.Sprintf("%x", sha256.Sum256([]byte(path)))
			if t.Mode == "" {
				t.Mode = "functional"
			}
			if t.Flows == 0 {
				t.Flows = 1
				if t.Profile == "multiple" {
					t.Flows = 8
				}
			}
			if t.Engine == "iperf3" && t.Profile != "udp-single" && t.TCP == 0 {
				t.TCP = 10
			}
			t.Loopback = t.Loopback || slices.Contains(t.Interfaces, "lo")
			rows = append(rows, t)
		} else {
			issues["uncommitted trial"]++
		}
		return nil
	})
	sort.Slice(rows, func(i, j int) bool { return rows[i].Time < rows[j].Time })
	return rows, issues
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
		if err := syscall.Kill(-s.cmd.Process.Pid, syscall.SIGINT); err != nil {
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
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true, Pdeathsig: syscall.SIGTERM}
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
			if b, err := os.ReadFile(filepath.Join(dir, "manifest.json")); err == nil {
				var m runManifest
				if json.Unmarshal(b, &m) == nil && m.State == "inconclusive" {
					s.status = "Inconclusive"
				}
			}
		}
	}()
}
func (s *server) state(w http.ResponseWriter, r *http.Request) {
	rows, smoke := []Trial{}, []Trial{}
	trials, issues := s.discover()
	for _, t := range trials {
		if t.Loopback {
			smoke = append(smoke, t)
		} else {
			rows = append(rows, t)
		}
	}
	s.Lock()
	defer s.Unlock()
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]any{"issues": issues, "version": version, "commit": revision, "rows": rows, "smoke_rows": smoke, "status": s.status, "enabled": len(s.args) > 0, "target": strings.Join(s.args, " ")})
}
func (s *server) metrics(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/plain; version=0.0.4")
	latest := map[string]Trial{}
	for _, t := range s.trials() {
		labels := fmt.Sprintf("arch=%q,profile=%q,engine=%q,seconds=\"%d\",pps=\"%d\"", t.Arch, t.Profile, t.Engine, t.Seconds, t.PPS)
		labels += fmt.Sprintf(",mode=%q,flows=\"%d\",tcp_mbps=\"%d\"", t.Mode, t.Flows, t.TCP)
		labels += fmt.Sprintf(",rxq=\"%d\",workers=\"%d\"", t.Queue.RXQ, t.Queue.Workers)
		labels += fmt.Sprintf(",monitoring=%q", t.Monitoring)
		labels += fmt.Sprintf(`,loopback="%t"`, t.Loopback)
		labels += fmt.Sprintf(`,environment=%q,network_path=%q,budget_mbps="%d",stream_mbps="%d"`, t.Environment, t.NetworkPath, t.Budget, t.Stream)
		if t.Ceiling != nil {
			labels += fmt.Sprintf(`,configured_ceiling_mbps="%d"`, *t.Ceiling)
		}
		latest[labels] = t
	}
	for labels, t := range latest {
		prefix := "packetforge_"
		if t.NetworkPath == "direct" {
			prefix += "baseline_"
		}
		if t.Loopback {
			prefix += "smoke_"
		}
		for k, v := range map[string]*float64{"ram_percent": t.RAM, "latency_us": t.Latency, "tcp_rtt_us": t.RTT, "package_watts": t.Watts, "wire_gbps": t.Wire, "gbps": t.Gbps, "mpps": t.Mpps, "loss_percent": t.Loss, "trial_timestamp_seconds": &t.Time} {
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
	newest := time.Now().Add(-21 * time.Second)
	data := []byte("null")
	filepath.WalkDir(s.root, func(path string, d fs.DirEntry, err error) error {
		if err != nil || d.Name() != "hardware.live" || !d.Type().IsRegular() {
			return nil
		}
		info, err := d.Info()
		if err == nil && info.ModTime().After(newest) {
			if b, err := os.ReadFile(path); err == nil && json.Valid(b) {
				var sample struct {
					Requested float64 `json:"requested_s"`
				}
				if json.Unmarshal(b, &sample) == nil && time.Since(info.ModTime()).Seconds() <= max(3, 2*min(sample.Requested, 10)) {
					newest, data = info.ModTime(), b
				}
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
	mux.HandleFunc("/history", s.history)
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
	done := make(chan os.Signal, 1)
	signal.Notify(done, os.Interrupt, syscall.SIGTERM)
	go func() {
		<-done
		s.Lock()
		if s.cmd != nil {
			syscall.Kill(-s.cmd.Process.Pid, syscall.SIGINT)
		}
		s.args = nil
		s.Unlock()
		for {
			s.Lock()
			idle := s.cmd == nil
			s.Unlock()
			if idle {
				os.Exit(0)
			}
			time.Sleep(100 * time.Millisecond)
		}
	}()
	httpServer := &http.Server{Addr: addr, Handler: handler, ReadHeaderTimeout: 5 * time.Second, IdleTimeout: 30 * time.Second}
	log.Fatal(httpServer.ListenAndServe())
}
