CLANG ?= clang
PREFIX ?= /usr/local
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)

all: probe.bpf.o xdp.bpf.o

%.bpf.o: %.bpf.c
	$(CLANG) -target bpf -O2 -g -Wall -Werror $(INCLUDES) -c $< -o $@

.PHONY: install test
install: all
	install -Dm755 packetforge.py $(DESTDIR)$(PREFIX)/lib/packetforge/packetforge
	install -Dm644 probe.bpf.o $(DESTDIR)$(PREFIX)/lib/packetforge/probe.bpf.o
	install -Dm644 xdp.bpf.o $(DESTDIR)$(PREFIX)/lib/packetforge/xdp.bpf.o
	install -d $(DESTDIR)$(PREFIX)/bin
	ln -sfn ../lib/packetforge/packetforge $(DESTDIR)$(PREFIX)/bin/packetforge

test: all
	$(CC) -O2 $(INCLUDES) test_probe.c -o test_probe
	./test_probe
	$(CC) -O2 $(INCLUDES) test_xdp.c -o test_xdp
	./test_xdp
	python3 -B -m unittest -v
