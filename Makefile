CLANG ?= clang
PREFIX ?= /usr/local
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)

all_objects = cmd/packetforge/drops.bpf.o xdp/forwarder.bpf.o cmd/packetforge/probe.bpf.o cmd/packetforge/xdp.bpf.o
all: $(all_objects)

xdp/forwarder.bpf.o: xdp/forwarder.bpf.c
cmd/packetforge/drops.bpf.o: ebpf/drop_monitor.bpf.c
cmd/packetforge/probe.bpf.o: ebpf/packet_monitor.bpf.c
cmd/packetforge/xdp.bpf.o: xdp/packet_counter.bpf.c
$(all_objects):
	$(CLANG) -target bpf -O2 -g -Wall -Werror $(INCLUDES) -c $< -o $@

.PHONY: install test
install: all
	install -Dm755 cmd/packetforge/packetforge.py $(DESTDIR)$(PREFIX)/lib/packetforge/packetforge
	install -m644 cmd/packetforge/drops.bpf.o cmd/packetforge/pf_inventory.py cmd/packetforge/pf_drops.py $(DESTDIR)$(PREFIX)/lib/packetforge/
	install -Dm644 cmd/packetforge/probe.bpf.o $(DESTDIR)$(PREFIX)/lib/packetforge/probe.bpf.o
	install -Dm644 cmd/packetforge/xdp.bpf.o $(DESTDIR)$(PREFIX)/lib/packetforge/xdp.bpf.o
	install -d $(DESTDIR)$(PREFIX)/bin
	ln -sfn ../lib/packetforge/packetforge $(DESTDIR)$(PREFIX)/bin/packetforge

test: all
	$(CC) -O2 $(INCLUDES) tests/test_probe.c -o test_probe
	./test_probe
	$(CC) -O2 $(INCLUDES) tests/test_xdp.c -o test_xdp
	./test_xdp
	PYTHONPATH=cmd/packetforge python3 -B -m unittest discover -s tests -v

.PHONY: all firewall test-firewall
firewall:
	$(MAKE) -C cmd/packetforge/firewall

test-firewall:
	$(MAKE) -C cmd/packetforge/firewall test

# Optional userspace forwarder. Keep DPDK out of the monitor build.
DPDK_CFLAGS ?= $(shell pkg-config --cflags libdpdk)
DPDK_LIBS ?= $(shell pkg-config --libs libdpdk)
.PHONY: dpdk test-dpdk
dpdk: dpdk/packetforge-dpdk

dpdk/packetforge-dpdk: dpdk/main.c dpdk/forwarder.c dpdk/statistics.c dpdk/forwarder.h
	$(CC) -std=gnu11 -O3 -Wall -Wextra $(CFLAGS) $(DPDK_CFLAGS) $(filter %.c,$^) -o $@ $(LDFLAGS) $(DPDK_LIBS)

test-dpdk: dpdk
	python3 tests/dpdk_pcap.py

.PHONY: test-benchmarks
test-benchmarks:
	python3 -B -m unittest discover -s tests -p test_benchmarks.py -v

.PHONY: dashboard test-dashboard
dashboard:
	cd dashboard && npm ci && npm run build && go build -o packetforge-dashboard .

test-dashboard: dashboard
	cd dashboard && go test ./...

.PHONY: test-xdp-pair
test-xdp-pair: all
	unshare --net python3 -B tests/xdp_pair.py

.PHONY: test-drops
test-drops: all
	python3 -B tests/drop_trace.py
