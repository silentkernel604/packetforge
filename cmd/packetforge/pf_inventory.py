"""Local Linux inventory. No network metadata requests or device changes."""
import datetime
import json
import os
import platform
import re
import subprocess
from pathlib import Path
from pf_version import VERSION, commit


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip() or None
    except OSError:
        return None


def integer(path):
    text = read(path)
    return int(text) if text and text.isdecimal() else None


def command(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace",
                                timeout=3, env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
        return (result.stdout.strip() or None) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def fields(text):
    return dict((k.strip(), v.strip()) for line in (text or "").splitlines()
                for k, sep, v in [line.partition(":")] if sep)


def cpu_info():
    info = [fields(block) for block in (read("/proc/cpuinfo") or "").split("\n\n")]
    cores, threads = set(), {}
    for entry in info:
        index = entry.get("processor")
        if not index or not index.isdecimal():
            continue
        path = Path("/sys/devices/system/cpu") / ("cpu"+index)
        siblings = read(path/"topology/thread_siblings_list")
        if siblings:
            cores.add(siblings)
        khz = integer(path/"cpufreq/scaling_cur_freq")
        mhz = entry.get("cpu MHz", "")
        frequency = float(mhz) if re.fullmatch(r"\d+(\.\d+)?", mhz) else None
        threads[index] = dict(thread_siblings=siblings, socket=integer(path/"topology/physical_package_id"),
                              frequency_mhz=khz/1000 if khz else frequency,
                              governor=read(path/"cpufreq/scaling_governor"))
    model = info[0].get("model name") or info[0].get("Processor") or info[0].get("Hardware")
    return dict(model=model, architecture=platform.machine(), threads=len(threads) or os.cpu_count(),
                cores=len(cores) if threads and all(t["thread_siblings"] for t in threads.values()) else None,
                affinity=sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None,
                sockets=len({t["socket"] for t in threads.values() if t["socket"] is not None}) or None,
                logical_cpus=threads)


def irq_affinity(name, pci, interrupts):
    numbers = {f.name for f in (pci/"msi_irqs").glob("*") if f.name.isdecimal()}
    legacy = integer(pci/"irq")
    if not numbers and legacy:
        numbers.add(str(legacy))
    numbers.update(re.findall(r"^\s*(\d+):.*(?<![\w.])"+re.escape(name)+r"(?![\w.])",
                              interrupts, re.M))
    return {irq: dict(configured=read(f"/proc/irq/{irq}/smp_affinity_list"),
                      effective=read(f"/proc/irq/{irq}/effective_affinity_list"))
            for irq in sorted(numbers, key=int)} or None


def nic_info(path, interrupts):
    name = path.name
    device = (path/"device").resolve()
    pci = next((p for p in (device, *device.parents)
                if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", p.name)), device)
    info = fields(command("ethtool", "-i", name))
    driver = info.get("driver") or ((device/"driver").resolve().name if (device/"driver").exists() else None)
    model = command("lspci", "-s", pci.name, "-nn") if (pci/"config").exists() else None
    if not model and driver == "virtio_net":
        model = "Virtio network device"
    rss = command("ethtool", "-x", name)
    if rss:
        # Do not store the host's RSS secret.
        rss = re.sub(r"(?ims)^\s*RSS hash key:.*?(?=^RSS hash function:|\Z)", "", rss).strip()
    speed = integer(path/"speed")
    link = fields(command("ethtool", name))
    if not speed:
        m = re.fullmatch(r"(\d+)Mb/s", link.get("Speed", ""))
        speed = int(m[1]) if m else None
    features = fields(command("ethtool", "-k", name))
    features.pop("Features for "+name, None)
    virtual_type = {"gve":"gVNIC", "virtio_net":"virtio", "ena":"ENA", "hv_netvsc":"Hyper-V",
                    "vmxnet3":"VMXNET3"}.get(driver)
    return dict(virtual_nic_type=virtual_type, model=model, vendor_id=read(pci/"vendor"), device_id=read(pci/"device"),
                bus=info.get("bus-info") or (pci.name if (pci/"config").exists() else None),
                driver=driver, driver_version=info.get("version") or read(device/"driver/module/version"),
                firmware=info.get("firmware-version"), numa_node=integer(pci/"numa_node"),
                mtu=integer(path/"mtu"), carrier=integer(path/"carrier"), speed_mbps=speed, duplex=read(path/"duplex"),
                rx_queues=len(list((path/"queues").glob("rx-*"))),
                tx_queues=len(list((path/"queues").glob("tx-*"))),
                rss=dict(indirection=rss, **{kind:command("ethtool", "-n", name, "rx-flow-hash", kind)
                                             for kind in ("tcp4","udp4","tcp6","udp6")}),
                irq_affinity=irq_affinity(name, pci, interrupts),
                offloads=features or None)


def cloud_info(provider, dmi):
    # Use only public local cloud-init fields. Never access the metadata service.
    try:
        data = json.loads(read("/run/cloud-init/instance-data.json") or "{}")
        common, meta = data.get("v1") or {}, (data.get("ds") or {}).get("meta_data") or {}
        size = (meta.get("instance_type") or meta.get("instance-type") or
                (meta.get("instance") or {}).get("machineType") or
                (meta.get("compute") or {}).get("vmSize"))
        provider = common.get("cloud_name") or provider
        zone, region = common.get("availability_zone"), common.get("region")
    except (ValueError, AttributeError):
        zone = region = size = None
    if not size and provider in ("AWS", "aws"):
        size = dmi["product_name"]
    values = dict(provider=provider, region=region, zone=zone, instance_type=size)
    return {k:v.split("/")[-1] if isinstance(v,str) else None for k,v in values.items()}


def pci_network_devices(interrupts):
    # Includes interfaces bound to vfio-pci without Linux netdevs.
    devices = {}
    for path in sorted(Path("/sys/bus/pci/devices").glob("*")):
        if not (read(path/"class") or "").startswith("0x02"):
            continue
        devices[path.name] = dict(model=command("lspci", "-s", path.name, "-nn"),
            vendor_id=read(path/"vendor"), device_id=read(path/"device"),
            driver=(path/"driver").resolve().name if (path/"driver").exists() else None,
            numa_node=integer(path/"numa_node"), irq_affinity=irq_affinity(path.name, path, interrupts))
    return devices


def inventory():
    nodes = {}
    for node in sorted(Path("/sys/devices/system/node").glob("node[0-9]*")):
        nodes[node.name] = dict(cpus=read(node/"cpulist"), distances=read(node/"distance"),
                                memory=fields(read(node/"meminfo")).get("Node "+node.name[4:]+" MemTotal"))
    dmi = {k: read("/sys/class/dmi/id/"+k) for k in ("sys_vendor","product_name","product_version","product_sku")}
    brand = " ".join(v for v in dmi.values() if v).lower()
    provider = next((value for key,value in (("amazon ec2","AWS"), ("google compute engine","GCP"),
                     ("azure","Azure"), ("digitalocean","DigitalOcean"), ("openstack","OpenStack"))
                     if key in brand), None)
    mem = re.search(r"^MemTotal:\s+(\d+) kB", read("/proc/meminfo") or "", re.M)
    interrupts = read("/proc/interrupts") or ""
    available = re.search(r"^MemAvailable:\s+(\d+) kB", read("/proc/meminfo") or "", re.M)
    iperf = command("iperf3","--version")
    from importlib.metadata import version, PackageNotFoundError
    try:
        trex = version("trex-stl-lib")
    except PackageNotFoundError:
        trex = None
    result = dict(inventory_version=1, software=dict(packetforge=VERSION, git_commit=commit(),
                  iperf3=iperf.splitlines()[0] if iperf else None, trex=trex,
                  dpdk=command("pkg-config","--modversion","libdpdk")),
                numa_nodes=len(nodes) or None, available_bytes=int(available[1])*1024 if available else None, captured_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                kernel=platform.release(), cpu=cpu_info(), ram_bytes=int(mem[1])*1024 if mem else None,
                numa=nodes or None, virtualization=dict(vm=command("systemd-detect-virt","--vm"),
                container=command("systemd-detect-virt","--container"), hypervisor=read("/sys/hypervisor/type")),
                platform=dmi, cloud=cloud_info(provider, dmi), pci_network=pci_network_devices(interrupts),
                interfaces={p.name: nic_info(p, interrupts) for p in sorted(Path("/sys/class/net").glob("*"))})
    result["fingerprint"] = fingerprint(result)
    return result


def fingerprint(data):
    """Hash the static environment only. Exclude run settings and live observations."""
    import hashlib
    keys = ("kernel","cpu","ram_bytes","numa","virtualization","platform","cloud",
            "interfaces","pci_network","dpdk")
    selected = {k:data.get(k) for k in keys}
    def stable(value):
        if isinstance(value,dict):
            return {k:stable(v) for k,v in value.items() if k not in
                    ("frequency_mhz","available_bytes","captured_at","carrier","effective")}
        return value
    return hashlib.sha256(json.dumps(stable(selected),sort_keys=True).encode()).hexdigest()
