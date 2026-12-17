package main

import (
	"net/netip"
	"slices"
)

type cloudProof struct {
	Devices []string `json:"devices"`
	Deltas  []count  `json:"byte_deltas"`
	Source  string   `json:"source"`
	Server  string   `json:"server"`
}

func (t *Trial) validEnvironment() bool {
	if t.Environment == "" {
		t.Environment = "unknown"
		if t.Loopback {
			t.Environment = "loopback"
		}
	}
	if t.Loopback != (t.Environment == "loopback") {
		return false
	}
	p := t.Proof
	switch t.Environment {
	case "physical", "unknown", "virtual-lab", "loopback":
		return t.NetworkPath == "" && t.Stream == 0 && t.Budget == 0 && t.Ceiling == nil && p == nil && t.Profile != "udp-single"
	case "cloud-vm":
	default:
		return false
	}
	if t.Engine != "iperf3" || t.Arch != "linux" || t.Mode != "functional" || t.Seconds > 60 || p == nil ||
		!slices.Equal(t.Interfaces, p.Devices) || t.Stream < 1 || t.Stream > 10000 || t.Budget > 10000 ||
		(t.Ceiling != nil && (*t.Ceiling < t.Budget || *t.Ceiling > 1000000)) {
		return false
	}
	if t.Profile != "udp-single" && t.TCP != t.Stream {
		return false
	}
	streams := 1
	if t.Profile == "tcp-multiple" {
		streams = 4
	}
	if t.Profile == "tcp-bidirectional" {
		streams = 2
	}
	if t.Stream*streams > t.Budget {
		return false
	}
	a, _ := netip.ParseAddr(p.Source)
	b, _ := netip.ParseAddr(p.Server)
	if !a.Is4() || !b.Is4() || !a.IsPrivate() || !b.IsPrivate() || a == b {
		return false
	}
	for _, v := range p.Deltas {
		if v == 0 {
			return false
		}
	}
	for _, v := range t.Delivered {
		if v == 0 {
			return false
		}
	}
	if len(t.Delivered) == 0 || slices.Contains(t.Interfaces, "") {
		return false
	}
	d := p.Deltas
	if t.NetworkPath == "direct" {
		return len(t.Interfaces) == 1 && len(d) == 2 && d[1] >= t.Delivered[0] && (len(t.Delivered) == 1 || d[0] >= t.Delivered[1])
	}
	return t.NetworkPath == "routed" && len(t.Interfaces) == 2 && t.Interfaces[0] != t.Interfaces[1] &&
		len(d) == 4 && min(d[0], d[3]) >= t.Delivered[0] && (len(t.Delivered) == 1 || min(d[1], d[2]) >= t.Delivered[1])
}
