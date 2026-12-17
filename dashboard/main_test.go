package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMetrics(t *testing.T) {
	s := server{root: t.TempDir()}
	os.WriteFile(filepath.Join(s.root, "one.json"), []byte(`{"arch":"linux","timestamp":1,"gbps":1.5,"cpu_pct":{"cpu0":50},"frame_counts":{"64":20}}`), 0600)
	w := httptest.NewRecorder()
	s.metrics(w, nil)
	if !strings.Contains(w.Body.String(), "packetforge_frames") || strings.Contains(w.Body.String(), "packetforge_mpps") {
		t.Fatal(w.Body.String())
	}
}
func TestControl(t *testing.T) {
	s := server{root: t.TempDir()}
	request := func(path string) int {
		r := httptest.NewRequest("POST", path, nil)
		r.Header.Set("X-PacketForge", "1")
		w := httptest.NewRecorder()
		s.control(w, r)
		return w.Code
	}
	if request("/start") != 403 {
		t.Fatal("read-only")
	}
	// Substitute a local sleeper for the benchmark controller.
	bin := filepath.Join(s.root, "python3")
	os.WriteFile(bin, []byte("#!/bin/sh\nexec /bin/sleep 10\n"), 0700)
	t.Setenv("PATH", s.root)
	s.args = []string{"linux"}
	if request("/start") != 200 || request("/start") != 409 || request("/stop") != 200 {
		t.Fatal("control failure")
	}
	for i := 0; i < 100; i++ {
		time.Sleep(10 * time.Millisecond)
		s.Lock()
		state := s.status
		s.Unlock()
		if state == "Stopped" {
			return
		}
	}
	t.Fatal("failed to stop")
}

func TestUnverifiedXDP(t *testing.T) {
	s := server{root: t.TempDir()}
	os.WriteFile(filepath.Join(s.root, "old.json"), []byte(`{"arch":"xdp","timestamp":1,"gbps":1.5}`), 0600)
	if len(s.trials()) != 0 {
		t.Fatal("accepted historical XDP result without validation")
	}
}

func TestQueueEligibility(t *testing.T) {
	s := server{root: t.TempDir()}
	file := filepath.Join(s.root, "multi.json")
	for _, eligible := range []string{"false", "true"} {
		data := `{"arch":"dpdk","profile":"multiple","timestamp":1,"gbps":1.5,"queue_validation":{"rxq":4,"workers":4,"eligible":` + eligible + `}}`
		os.WriteFile(file, []byte(data), 0600)
		if (len(s.trials()) == 1) != (eligible == "true") {
			t.Fatal("wrong queue eligibility")
		}
	}
}

func TestSmokeIsolation(t *testing.T) {
	s := server{root: t.TempDir()}
	for file, row := range map[string]string{
		"older.json":  `{"arch":"linux","profile":"tcp-single","engine":"iperf3","timestamp":1,"gbps":1.5,"loopback":false}`,
		"legacy.json": `{"arch":"linux","profile":"tcp-single","engine":"iperf3","timestamp":2,"gbps":42,"interfaces":["lo"]}`,
		"latest.json": `{"arch":"linux","profile":"tcp-single","engine":"iperf3","timestamp":3,"gbps":99,"loopback":true,"cpu_pct":{"cpu0":90},"hardware":{"samples":3}}`,
	} {
		if err := os.WriteFile(filepath.Join(s.root, file), []byte(row), 0600); err != nil {
			t.Fatal(err)
		}
	}
	w := httptest.NewRecorder()
	s.state(w, nil)
	var response struct {
		Rows  []Trial `json:"rows"`
		Smoke []Trial `json:"smoke_rows"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	if len(response.Rows) != 1 || response.Rows[0].Loopback || response.Rows[0].Time != 1 || len(response.Smoke) != 2 || !response.Smoke[0].Loopback || !response.Smoke[1].Loopback || response.Smoke[1].Hardware.Samples != 3 {
		t.Fatal(w.Body.String())
	}
	w = httptest.NewRecorder()
	s.metrics(w, nil)
	body := w.Body.String()
	for _, want := range []string{"packetforge_gbps{", "packetforge_smoke_gbps{", `loopback="true"} 99`, `loopback="false"} 1.5`, "packetforge_smoke_cpu_percent{"} {
		if !strings.Contains(body, want) {
			t.Fatal(body)
		}
	}
	if strings.Contains(body, "packetforge_cpu_percent{") || strings.Contains(body, "} 42\n") {
		t.Fatal(body)
	}
}

func TestLiveExpiry(t *testing.T) {
	s := server{root: t.TempDir()}
	path := filepath.Join(s.root, "hardware.live")
	data := `{"loopback":true,"elapsed_s":1}`
	if err := os.WriteFile(path, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{data, "null"} {
		w := httptest.NewRecorder()
		s.live(w, nil)
		if w.Body.String() != want || len(s.trials()) != 0 {
			t.Fatal(w.Body.String())
		}
		stale := time.Now().Add(-time.Minute)
		if err := os.Chtimes(path, stale, stale); err != nil {
			t.Fatal(err)
		}
	}
}
