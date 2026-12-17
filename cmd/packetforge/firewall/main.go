// PacketForge firewall controls one transient XDP link per process.
package main

import (
	"bufio"
	"bytes"
	_ "embed"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/cilium/ebpf"
	"github.com/cilium/ebpf/link"
	"github.com/cilium/ebpf/rlimit"
)

//go:embed filter.o
var object []byte

// This order matches enum category in xdp/firewall.bpf.c.
var classes = [...]string{"tcp4", "udp4", "icmp4", "other4", "tcp6", "udp6", "icmp6", "other6", "arp", "nonip", "invalid"}

type decision struct{ Slot, Deny uint8 }
type policy struct {
	Generation uint64
	Table      [len(classes)]decision
	Padding    [2]byte
}
type counter struct{ Generation, Hits uint64 }
type config struct {
	Policy policy
	Labels []string
	Denied []bool
}

func matches(selector, class string) bool {
	switch selector {
	case "tcp", "udp", "icmp":
		return selector+"4" == class || selector+"6" == class
	case "ipv4", "ipv6":
		return strings.HasSuffix(class, selector[3:])
	}
	return selector == class
}

func parse(r io.Reader, generation uint64) (config, error) {
	var c config
	c.Policy.Generation = generation
	c.Labels = []string{"default"}
	c.Denied = []bool{false}
	var seenDefault bool
	s := bufio.NewScanner(r)
	for line := 1; s.Scan(); line++ {
		text, _, _ := strings.Cut(s.Text(), "#")
		f := strings.Fields(text)
		if len(f) == 0 {
			continue
		}
		if len(f) != 2 {
			return c, fmt.Errorf("line %d: expected two words", line)
		}
		action, selector := f[0], f[1]
		if action == "default" {
			if seenDefault || (selector != "allow" && selector != "deny") {
				return c, fmt.Errorf("line %d: invalid or repeated default", line)
			}
			seenDefault = true
			c.Denied[0] = selector == "deny"
			c.Labels[0] = "default " + selector
			continue
		}
		if action != "allow" && action != "deny" {
			return c, fmt.Errorf("line %d: expected allow or deny", line)
		}
		d := decision{Slot: uint8(len(c.Labels))}
		if action == "deny" {
			d.Deny = 1
		}
		used := false
		for i, class := range classes {
			if c.Policy.Table[i].Slot == 0 && matches(selector, class) {
				c.Policy.Table[i] = d
				used = true
			}
		}
		if !used {
			return c, fmt.Errorf("line %d: unknown or fully shadowed selector %q", line, selector)
		}
		c.Labels = append(c.Labels, action+" "+selector)
		c.Denied = append(c.Denied, d.Deny == 1)
	}
	if err := s.Err(); err != nil {
		return c, err
	}
	if !seenDefault {
		return c, fmt.Errorf("missing default allow or default deny")
	}
	if c.Denied[0] {
		for i, d := range c.Policy.Table {
			if d.Slot == 0 {
				c.Policy.Table[i].Deny = 1
			}
		}
	}
	return c, nil
}

func readConfig(path string, generation uint64) (config, error) {
	f, err := os.Open(path)
	if err != nil {
		return config{}, err
	}
	defer f.Close()
	return parse(f, generation)
}

func report(m *ebpf.Map, c config) error {
	var pass, drop uint64
	var rows strings.Builder
	for i, label := range c.Labels {
		var values []counter
		if err := m.Lookup(uint32(i), &values); err != nil {
			return err
		}
		var hits uint64
		for _, v := range values {
			if v.Generation == c.Policy.Generation {
				hits += v.Hits
			}
		}
		if c.Denied[i] {
			drop += hits
		} else {
			pass += hits
		}
		fmt.Fprintf(&rows, "  %-18s %d\n", label, hits)
	}
	fmt.Printf("generation=%d packets=%d allowed=%d dropped=%d\n%s", c.Policy.Generation, pass+drop, pass, drop, rows.String())
	return nil
}

func reload(path string, active *config, publish func(config) error) error {
	next, err := readConfig(path, active.Policy.Generation+1)
	if err != nil {
		return err
	}
	if err = publish(next); err != nil {
		return err
	}
	*active = next
	return nil
}

func run() error {
	name := flag.String("interface", "", "lab interface")
	file := flag.String("config", "", "path to persistent rules file")
	check := flag.Bool("check", false, "validate rules without loading BPF")
	generic := flag.Bool("generic", false, "use generic XDP instead of native driver mode")
	flag.Parse()
	if *file == "" || flag.NArg() != 0 {
		return fmt.Errorf("use -config PATH and either -check or -interface NAME")
	}
	active, err := readConfig(*file, 1)
	if err != nil {
		return err
	}
	if *check {
		fmt.Println("valid:", active.Labels)
		return nil
	}
	dev, err := net.InterfaceByName(*name)
	if err != nil {
		return err
	}
	signals := make(chan os.Signal, 4)
	signal.Notify(signals, syscall.SIGHUP, os.Interrupt, syscall.SIGTERM)
	defer signal.Stop(signals)
	if err := rlimit.RemoveMemlock(); err != nil {
		return err
	}
	spec, err := ebpf.LoadCollectionSpecFromReader(bytes.NewReader(object))
	if err != nil {
		return err
	}
	coll, err := ebpf.NewCollection(spec)
	if err != nil {
		return err
	}
	defer coll.Close()
	publish := func(c config) error { return coll.Maps["policies"].Put(uint32(0), c.Policy) }
	if err := publish(active); err != nil {
		return err
	}
	mode := link.XDPDriverMode
	if *generic {
		mode = link.XDPGenericMode
	}
	l, err := link.AttachXDP(link.XDPOptions{Program: coll.Programs["filter_rx"], Interface: dev.Index, Flags: mode})
	if err != nil {
		return err
	}
	defer l.Close()
	log.Printf("attached to %s pid=%d, send SIGHUP to reload %s", dev.Name, os.Getpid(), *file)
	ticker := time.NewTicker(5 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case sig := <-signals:
			if sig != syscall.SIGHUP {
				return report(coll.Maps["counters"], active)
			}
			if err := reload(*file, &active, publish); err != nil {
				log.Printf("reload rejected: %v", err)
				continue
			}
			log.Printf("loaded generation %d", active.Policy.Generation)
		case <-ticker.C:
			if err := report(coll.Maps["counters"], active); err != nil {
				log.Printf("statistics: %v", err)
			}
		}
	}
}

var version = "development"
var revision = "unknown"

func main() {
	if len(os.Args) == 2 && (os.Args[1] == "--version" || os.Args[1] == "version") {
		fmt.Printf("PacketForge v%s (%s)\n", version, revision)
		return
	}
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
