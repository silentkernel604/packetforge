package main

import (
	"bytes"
	"encoding/binary"
	"os"
	"strings"
	"testing"

	"github.com/cilium/ebpf"
)

func TestOrder(t *testing.T) {
	c, err := parse(strings.NewReader("allow tcp4\ndeny tcp\nallow icmp\ndefault deny\n"), 7)
	if err != nil {
		t.Fatal(err)
	}
	for i, want := range []decision{{1, 0}, {0, 1}, {3, 0}, {0, 1}, {2, 1}, {0, 1}, {3, 0}, {0, 1}, {0, 1}, {0, 1}, {0, 1}} {
		if got := c.Policy.Table[i]; got != want {
			t.Errorf("%s: %v want %v", classes[i], got, want)
		}
	}
}
func TestReject(t *testing.T) {
	for _, input := range []string{"", "deny tcp", "default deny\ndefault allow", "default allow\nallow typo", "default allow\ndeny ipv4\nallow tcp4", "default pass", "default allow\ndeny udp 53"} {
		if _, err := parse(strings.NewReader(input), 1); err == nil {
			t.Errorf("accepted %q", input)
		}
	}
}
func TestLayout(t *testing.T) {
	spec, err := ebpf.LoadCollectionSpecFromReader(bytes.NewReader(object))
	if err != nil {
		t.Fatal(err)
	}
	if int(spec.Maps["policies"].ValueSize) != binary.Size(policy{}) || int(spec.Maps["counters"].ValueSize) != binary.Size(counter{}) || int(spec.Maps["counters"].MaxEntries) != len(classes)+1 || spec.Programs["filter_rx"].Type != ebpf.XDP {
		t.Fatal("Go/BPF layout mismatch")
	}
}
func TestKernel(t *testing.T) {
	if os.Getenv("PF_TEST_KERNEL") != "1" {
		t.Skip("optional BPF test run")
	}
	spec, err := ebpf.LoadCollectionSpecFromReader(bytes.NewReader(object))
	if err != nil {
		t.Fatal(err)
	}
	coll, err := ebpf.NewCollection(spec)
	if err != nil {
		t.Fatal(err)
	}
	defer coll.Close()
	packet := make([]byte, 64)
	packet[12], packet[14], packet[23] = 8, 0x45, 17
	for n, action := range []string{"deny", "allow"} {
		c, err := parse(strings.NewReader("default allow\n"+action+" udp"), uint64(n+1))
		if err != nil {
			t.Fatal(err)
		}
		if err := coll.Maps["policies"].Put(uint32(0), c.Policy); err != nil {
			t.Fatal(err)
		}
		got, _, err := coll.Programs["filter_rx"].Test(packet)
		if err != nil || got != uint32(n+1) {
			t.Fatalf("verdict %d: %v", got, err)
		}
		var counts []counter
		if err := coll.Maps["counters"].Lookup(uint32(1), &counts); err != nil {
			t.Fatal(err)
		}
		var hits uint64
		for _, v := range counts {
			if v.Generation == c.Policy.Generation {
				hits += v.Hits
			}
		}
		if hits != 1 {
			t.Fatalf("hits %d", hits)
		}
	}
}

func TestReload(t *testing.T) {
	path := t.TempDir() + "/rules"
	active := config{Policy: policy{Generation: 4}}
	if err := os.WriteFile(path, []byte("default typo"), 0600); err != nil {
		t.Fatal(err)
	}
	if reload(path, &active, func(config) error { t.Fatal("published invalid file"); return nil }) == nil {
		t.Fatal("accepted invalid reload")
	}
	if err := os.WriteFile(path, []byte("default deny"), 0600); err != nil {
		t.Fatal(err)
	}
	if reload(path, &active, func(config) error { return os.ErrPermission }) == nil || active.Policy.Generation != 4 {
		t.Fatal("failed publish changed policy")
	}
	if err := reload(path, &active, func(config) error { return nil }); err != nil || active.Policy.Generation != 5 || !active.Denied[0] {
		t.Fatal("valid update failed")
	}
}
