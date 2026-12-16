CLANG ?= clang
PREFIX ?= /usr/local
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)

all_objects = cmd/packetforge/probe.bpf.o cmd/packetforge/xdp.bpf.o
all: $(all_objects)

cmd/packetforge/probe.bpf.o: ebpf/packet_monitor.bpf.c
cmd/packetforge/xdp.bpf.o: xdp/packet_counter.bpf.c
$(all_objects):
	$(CLANG) -target bpf -O2 -g -Wall -Werror $(INCLUDES) -c $< -o $@

.PHONY: install test
install: all
	install -Dm755 cmd/packetforge/packetforge.py $(DESTDIR)$(PREFIX)/lib/packetforge/packetforge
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
