CLANG ?= clang
INCLUDES = -I/usr/include/$(shell cc -dumpmachine) $(CPPFLAGS)
.PHONY: all test
all: packetforge-fw

filter.o: ../../../xdp/firewall.bpf.c
	$(CLANG) -O2 -g -target bpf -Wall -Werror $(INCLUDES) -c $< -o $@

packetforge-fw: filter.o go.mod go.sum $(wildcard *.go)
	go build -o $@ .

test: all
	$(CC) -O2 $(INCLUDES) ../../../tests/test_firewall.c -o test_filter
	./test_filter
	go test ./...
