# First observations

After [installation](installation.md), run these read-only checks.

```sh
packetforge version
packetforge doctor
packetforge doctor --json --profile monitor
packetforge inspect --output inventory.json
packetforge monitor --interface lo --stats-only --once
```

Doctor profiles include monitor, xdp, dpdk and benchmark. Exit 0 means no required check failed. REVIEW includes warnings or unavailable optional checks. Exit 1 signals a required failure. Exit 2 means invalid arguments. Doctor never attaches a probe or certifies hardware.

On a dedicated lab port, replace eth0 with its actual name. Stop each command with Ctrl+C before moving to the next. The XDP analyzer temporarily attaches a pass-through program.

```sh
sudo packetforge monitor --interface eth0
sudo packetforge drops --interface eth0
sudo packetforge xdp --interface eth0
```

Next, try the [loopback dashboard exercise](../dashboard/README.md#enable-test-controls) or [plan an isolated experiment](validation/hardware-lab.md).
