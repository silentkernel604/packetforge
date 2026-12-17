# XDP validation

Run `sudo make test-xdp-pair` on the disposable lab host first. Use standalone dedicated Ethernet ports in generator order. Confirm ownership with iproute2, specify `--forward` and follow the [evidence checks](../../benchmarks/README.md#xdp-acceptance-checks). Record both program modes. Compare like modes and driver support. Check counters in each direction, receiver delivery and link cleanup. Record redirect errors separately. Stop on background traffic.
