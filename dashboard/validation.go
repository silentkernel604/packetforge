package main

import (
	"encoding/json"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

// A null JSON element must never stand in for a measured zero.
type count int64

func (n *count) UnmarshalJSON(data []byte) error {
	v, err := strconv.ParseUint(string(data), 10, 63)
	*n = count(v)
	return err
}

type evidence struct {
	Program   int64   `json:"program_id"`
	Modes     []count `json:"modes"`
	Redirects []count `json:"redirects"`
	Bytes     []count `json:"redirect_bytes,omitempty"`
	Delivered []count `json:"delivered"`
	Offered   []count `json:"offered,omitempty"`
}

type validation struct {
	Preflight evidence `json:"preflight"`
	Trial     evidence `json:"trial"`
}

func (e evidence) valid(tcp bool, directions int) bool {
	if e.Program <= 0 || len(e.Modes) != 2 || len(e.Redirects) != 2 || len(e.Delivered) != directions {
		return false
	}
	for _, m := range e.Modes {
		if m < 1 || m > 3 {
			return false
		}
	}
	if tcp {
		if len(e.Bytes) != 2 {
			return false
		}
		for i, n := range e.Redirects {
			if n == 0 || n > e.Bytes[i]/14 || (e.Bytes[i]-1)/65535 >= n {
				return false
			}
		}
	} else if len(e.Offered) != directions || (directions == 1 && e.Redirects[1] != 0) {
		return false
	}
	for i, d := range e.Delivered {
		if d == 0 {
			return false
		}
		if tcp {
			if d > e.Bytes[i] {
				return false
			}
		} else if d > e.Redirects[i] || e.Redirects[i] > e.Offered[i] {
			return false
		}
	}
	return true
}

func (t Trial) validXDP() bool {
	if t.Validation == nil || t.Loopback || len(t.Interfaces) != 2 ||
		t.Interfaces[0] == t.Interfaces[1] || slices.Contains(t.Interfaces, "lo") || slices.Contains(t.Interfaces, "") {
		return false
	}
	a, b := t.Validation.Preflight, t.Validation.Trial
	tcp := t.Engine == "iperf3"
	directions := 1
	if t.Profile == "bidirectional" || t.Profile == "tcp-bidirectional" {
		directions = 2
	}
	if !a.valid(tcp, 2) || !b.valid(tcp, directions) || a.Program != b.Program ||
		!slices.Equal(a.Modes, b.Modes) || !slices.Equal(b.Delivered, t.Delivered) {
		return false
	}
	if tcp {
		return true
	}
	if !slices.Equal(b.Offered, t.Offered) {
		return false
	}
	sent, received := t.Sent, t.Received
	for i, d := range b.Delivered {
		if sent < b.Offered[i] || received < d {
			return false
		}
		sent -= b.Offered[i]
		received -= d
	}
	return sent == 0 && received == 0
}

func (t Trial) validProfile() bool {
	switch t.Profile {
	case "udp-single", "tcp-single", "tcp-bidirectional", "tcp-multiple":
		return t.Engine == "iperf3"
	case "64", "128", "256", "512", "1024", "1518", "imix", "single", "multiple", "bidirectional":
		return t.Engine == "trex"
	}
	return false
}

func (t *Trial) accept(data []byte) bool {
	if t.Monitoring != "" && t.Monitoring != "minimal" && t.Monitoring != "standard" && t.Monitoring != "detailed" {
		return false
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(data, &fields) != nil {
		return false
	}
	if _, exists := fields["environment"]; exists && t.Environment == "" {
		return false
	}
	if t.Environment != "cloud-vm" {
		for _, k := range []string{"cloud_proof", "configured_ceiling_mbps", "budget_mbps", "network_path", "stream_mbps"} {
			if _, exists := fields[k]; exists {
				return false
			}
		}
	}
	if !t.validEnvironment() || t.Time <= 0 || t.Gbps == nil || *t.Gbps < 0 || (t.Load != nil && !*t.Load) {
		return false
	}
	switch t.Arch {
	case "linux", "dpdk":
	case "xdp":
		if !t.validProfile() || !t.validXDP() {
			return false
		}
	default:
		return false
	}
	expected := 1
	if t.Profile == "tcp-multiple" {
		expected = 4
	}
	var flags struct {
		Loopback *bool `json:"loopback"`
	}
	if json.Unmarshal(data, &flags) != nil || flags.Loopback == nil {
		return false
	}
	if string(t.Version) != "1" || t.TrialNumber < 1 || t.Seconds < 1 || !t.validProfile() ||
		(t.Mode != "functional" && t.Mode != "sustained" && t.Mode != "capacity") ||
		(t.Engine == "iperf3" && t.Profile != "udp-single" && t.TCP < 1) || (t.Engine == "trex" && t.PPS < 1) {
		return false
	}
	if t.Profile == "multiple" {
		if t.Flows < 2 || t.Flows > 64 {
			return false
		}
	} else if t.Flows != expected {
		return false
	}
	return t.measurement(data) && (t.Profile != "multiple" || (t.Queue.Eligible && t.completeQueues(data)))
}

var queueKey = regexp.MustCompile(`(?i)^(?:polled|driver)/rx[_-]?(?:queue[_-]?|q)?([0-9]+)[_-]packets$`)

// Recheck raw counters because older reports could ignore an incomplete port.
func (t Trial) completeQueues(data []byte) bool {
	var raw struct {
		Stable bool `json:"rss_stable"`
		RSS    map[string]struct {
			RXQ     int `json:"rxq"`
			Workers int `json:"workers"`
		} `json:"rss"`
		NIC map[string]json.RawMessage `json:"nic"`
	}
	if json.Unmarshal(data, &raw) != nil || !raw.Stable || t.Sent == 0 || len(raw.RSS) == 0 {
		return false
	}
	if t.Arch == "dpdk" {
		if len(raw.RSS) != 2 {
			return false
		}
	} else if len(t.Interfaces) > 0 {
		if len(raw.RSS) != len(t.Interfaces) {
			return false
		}
		for _, dev := range t.Interfaces {
			if _, ok := raw.RSS[dev]; !ok {
				return false
			}
		}
	}
	var other float64
	found := false
	for port, info := range raw.RSS {
		if info.Workers < 0 || info.Workers > info.RXQ || (t.Arch == "dpdk" && info.Workers == 0) {
			return false
		}
		bins := map[int]float64{}
		total := 0.0
		for path, value := range raw.NIC {
			dev, key, _ := strings.Cut(path, "/")
			if dev != port {
				continue
			}
			m := queueKey.FindStringSubmatch(key)
			if m == nil {
				continue
			}
			idx, err := strconv.Atoi(m[1])
			if err != nil || idx >= info.RXQ {
				return false
			}

			if _, dup := bins[idx]; dup {
				return false
			}
			var n count
			if json.Unmarshal(value, &n) != nil {
				return false
			}
			bins[idx] = float64(n)
			total += float64(n)
		}
		if info.RXQ < 1 || len(bins) != info.RXQ {
			return false
		}
		if port != t.Queue.Port {
			other += total
			continue
		}
		found = true
		if info.RXQ < 2 || info.RXQ != t.Queue.RXQ || info.Workers != t.Queue.Workers || info.Workers == 1 ||
			total < 0.9*float64(t.Sent) || total > 1.1*float64(t.Sent) {
			return false
		}
		for _, n := range bins {
			if n*float64(info.RXQ)*2 < total || n*float64(info.RXQ) > 2*total {
				return false
			}
		}
	}
	return found && other <= 0.1*float64(t.Sent)
}
