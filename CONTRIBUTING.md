# Contributing

PacketForge has one job: show, second by second, where throughput through a Linux box is lost. Changes that sharpen that are welcome. Changes that widen it (new traffic generators, dashboards, other platforms) belong in a discussion first.

- Run `make test`, and `sudo make smoke` if you change sampling or the drop tracer.
- New driver counters: add an `ethtool -S` excerpt to `tests/fixtures/ethtool-other-drivers.txt` and a case to `tests/test_counters.py`.
- Don't commit captured runs from machines you don't own; `packetforge inspect` output names hardware and cloud placement.
