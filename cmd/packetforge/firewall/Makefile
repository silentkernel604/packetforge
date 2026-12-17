CLANG ?= clang
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)
.PHONY: all test packetforge-fw
all: packetforge-fw

filter.o: ../../../xdp/firewall.bpf.c
	$(CLANG) -O2 -g -target bpf -Wall -Werror $(INCLUDES) -c $< -o $@

packetforge-fw: ../../../VERSION filter.o go.mod go.sum $(wildcard *.go)
	go build -ldflags "-X main.version=$$(cat ../../../VERSION) -X main.revision=$$(cat ../../../COMMIT 2>/dev/null || git rev-parse HEAD 2>/dev/null || echo unknown)" -o $@ .

test: all
	$(CC) -O2 $(INCLUDES) ../../../tests/test_firewall.c -o test_filter
	./test_filter
	go test ./...
