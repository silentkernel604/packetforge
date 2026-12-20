CLANG ?= clang
PREFIX ?= /usr/local
LIB := $(DESTDIR)$(PREFIX)/lib/packetforge
BPF_INCLUDES := -I/usr/include/$(shell cc -dumpmachine)

.PHONY: all test smoke install uninstall clean

all: packetforge/drop_reasons.bpf.o

packetforge/drop_reasons.bpf.o: bpf/drop_reasons.bpf.c
	$(CLANG) -target bpf -O2 -g -Wall -Werror $(BPF_INCLUDES) -c $< -o $@

# Unit tests: parsers, sampling and findings, from fixtures. No root needed.
test:
	python3 -B -m unittest discover -s tests -v

# End to end, as root: a transfer through a namespace router, with drops.
smoke: all
	tests/smoke.sh

install: all
	install -d $(LIB)/packetforge $(DESTDIR)$(PREFIX)/bin
	install -m 644 packetforge/*.py packetforge/drop_reasons.bpf.o $(LIB)/packetforge/
	printf '#!/usr/bin/python3 -I\nimport sys\nsys.path.insert(0, "%s")\nfrom packetforge.cli import main\nmain()\n' \
		"$(PREFIX)/lib/packetforge" > $(DESTDIR)$(PREFIX)/bin/packetforge
	chmod 755 $(DESTDIR)$(PREFIX)/bin/packetforge

uninstall:
	rm -rf $(LIB) $(DESTDIR)$(PREFIX)/bin/packetforge

clean:
	rm -f packetforge/drop_reasons.bpf.o
	rm -rf packetforge/__pycache__ tests/__pycache__
