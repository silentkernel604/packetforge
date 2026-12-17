# Installing PacketForge

Target Ubuntu 24.04 LTS or Debian 13 on Linux. For the source build install the base dependencies first.

```sh
sudo apt update
sudo apt install build-essential clang linux-libc-dev libbpf-dev python3 python3-jsonschema ethtool pciutils iproute2
make
make test
make doctor
sudo make install
packetforge --version
packetforge doctor --profile monitor
```

Use a current patched Go toolchain for optional components. The firewall module requires Go 1.25+, the dashboard module 1.22+. CI uses Go 1.26.12. Use Node 20+ and npm at build time for `make dashboard`. The resulting Go server embeds the browser assets. Run `make firewall` separately. Install libdpdk-dev, libpcap-dev and pkg-config for `make dpdk`. Base monitoring requires none of these optional builds. For [benchmarks](../benchmarks/README.md) run from the source tree with Python 3.10+ and the appropriate generator.

## Linux amd64 CLI archive

Verify the published SHA-256 file from a trusted channel with `sha256sum -c packetforge-0.9.0-beta.1-checksums.sha256` beside the artifacts. Extract the matching Linux amd64 archive and enter its directory. Install Python 3.10+, libbpf.so.1 (libbpf1 on Debian/Ubuntu), ethtool, iproute2 and pciutils. Run `sudo sh install.sh` and then `packetforge doctor`. The archive includes precompiled probes and the CLI. Use the source distribution for other components. Only install artifacts from trusted builds.

## Remove or stage

Use `sudo make uninstall` from source or `sudo sh install.sh uninstall` from the archive, with the original PREFIX. An installation made with `make install DESTDIR=/tmp/stage PREFIX=/opt/pf` is removed with `make uninstall DESTDIR=/tmp/stage PREFIX=/opt/pf`. Keep the prefix under trusted ownership. Uninstall preserves changed files, configurations and measurements. Older unmanaged installations must be reviewed and moved aside first. `make clean` removes build outputs in the checkout. Use [quick start](quickstart.md) next.
