CLANG ?= clang
PREFIX ?= /usr/local
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)

probe.bpf.o: probe.bpf.c
	$(CLANG) -target bpf -O2 -g -Wall -Werror $(INCLUDES) -c $< -o $@

.PHONY: install test
install: probe.bpf.o
	install -Dm755 packetforge.py $(DESTDIR)$(PREFIX)/lib/packetforge/packetforge
	install -Dm644 probe.bpf.o $(DESTDIR)$(PREFIX)/lib/packetforge/probe.bpf.o
	install -d $(DESTDIR)$(PREFIX)/bin
	ln -sfn ../lib/packetforge/packetforge $(DESTDIR)$(PREFIX)/bin/packetforge

test: probe.bpf.o
	$(CC) -O2 $(INCLUDES) test_probe.c -o test_probe
	./test_probe
	python3 -B -m unittest -v
