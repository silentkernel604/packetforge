package main

import (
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
