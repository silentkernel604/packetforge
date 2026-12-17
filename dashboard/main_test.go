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
		data := `{"arch":"dpdk","profile":"multiple","timestamp":1,"gbps":1.5,"sent":100,"rss_stable":true,"rss":{"0":{"rxq":2,"workers":2},"1":{"rxq":1,"workers":1}},"nic":{"0/polled/rx_q0_packets":50,"0/polled/rx_q1_packets":50,"1/polled/rx_q0_packets":0},"queue_validation":{"port":"0","rxq":2,"workers":2,"eligible":` + eligible + `}}`
		os.WriteFile(file, []byte(data), 0600)
		if (len(s.trials()) == 1) != (eligible == "true") {
			t.Fatal("wrong queue eligibility")
		}
		missing := strings.Replace(data, `,"1/polled/rx_q0_packets":0`, "", 1)
		if err := os.WriteFile(file, []byte(missing), 0600); err != nil {
			t.Fatal(err)
		}
		if len(s.trials()) != 0 {
			t.Fatal("accepted incomplete secondary port")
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

func TestTrialEvidence(t *testing.T) {
	s := server{root: t.TempDir()}
	fixture, err := os.ReadFile("../tests/xdp-trial-v1.json")
	if err != nil {
		t.Fatal(err)
	}
	check := func(data string, want bool) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(s.root, "trial.json"), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
		api, metrics := httptest.NewRecorder(), httptest.NewRecorder()
		s.state(api, nil)
		s.metrics(metrics, nil)
		if strings.Contains(api.Body.String(), `"arch":"xdp"`) != want || strings.Contains(metrics.Body.String(), "packetforge_gbps{") != want {
			t.Fatalf("wrong eligibility for %s", data)
		}
	}
	check(string(fixture), true)
	for _, change := range [][2]string{
		{`"schema_version": 1`, `"schema_version": 2`},
		{`"schema_version": 1`, `"schema_version": null`},
		{`"seconds": 5`, `"seconds": 0`},
		{`"preflight":`, `"preflight": null, "unused":`},
		{`"trial": {`, `"trial": {}, "unused": {`},
		{`"program_id": 10`, `"program_id": 11`},
		{`[1, 1]`, `[1, 2]`},
		{`[240, 240]`, `[240, 0]`},
		{`[5000, 0]`, `[5000, null]`},
		{`[5000, 0]`, `[0, 5000]`},
		{`[5000, 0]`, `[4999, 0]`},
		{`[5000, 0]`, `[5001, 0]`},
		{`"received": 5000`, `"received": 4999`},
	} {
		data := strings.Replace(string(fixture), change[0], change[1], 1)
		if data == string(fixture) || !json.Valid([]byte(data)) {
			t.Fatal(change)
		}
		check(data, false)
	}
}

func TestTCPProofAndFlows(t *testing.T) {
	e := evidence{Program: 1, Modes: []count{1, 1}, Redirects: []count{100, 10}, Bytes: []count{150000, 640}, Delivered: []count{140000}}
	if !e.valid(true, 1) {
		t.Fatal("valid TCP evidence")
	}
	e.Bytes[0] = 130000
	if e.valid(true, 1) {
		t.Fatal("insufficient redirected bytes")
	}
	s := server{root: t.TempDir()}
	data := `{"arch":"linux","engine":"iperf3","profile":"tcp-multiple","flows":1,"timestamp":1,"gbps":1}`
	if err := os.WriteFile(filepath.Join(s.root, "legacy.json"), []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	if rows := s.trials(); len(rows) != 1 || rows[0].Flows != 4 {
		t.Fatal(rows)
	}
}

func TestDropScopes(t *testing.T) {
	s := server{root: t.TempDir()}
	row := `{"arch":"linux","timestamp":1,"gbps":1,"inventory_file":"metadata/inventory.json","drop_analysis":{"host_backlog":0,"host_netfilter":null,"host_reasons":{"NO_SOCKET":3},"rx_queue_drops":{"eth0/driver/rx_q0_drops":1}}}`
	if err := os.WriteFile(filepath.Join(s.root, "one.json"), []byte(row), 0600); err != nil {
		t.Fatal(err)
	}
	w := httptest.NewRecorder()
	s.state(w, nil)
	for _, key := range []string{`"host_backlog":0`, `"host_netfilter":null`, `"NO_SOCKET":3`, `"eth0/driver/rx_q0_drops":1`, `"inventory_file":"metadata/inventory.json"`} {
		if !strings.Contains(w.Body.String(), key) {
			t.Fatal(w.Body.String())
		}
	}
}
