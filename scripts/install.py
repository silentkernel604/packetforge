"""Install only the CLI, tracking exact owned files for conservative uninstall."""
import hashlib
import json
import os
from pathlib import Path
import sys


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(action, prefix, commit="unknown"):
    home = Path(prefix).absolute()
    lib = home/"lib/packetforge"
    link = home/"bin/packetforge"
    target = "../lib/packetforge/packetforge"
    source = Path(__file__).resolve().parents[1]
    files = ["packetforge","pf_version.py","pf_doctor.py","pf_drops.py","pf_inventory.py",
             "drops.bpf.o","xdp.bpf.o","probe.bpf.o","VERSION","COMMIT"]
    manifest = lib/".installed.json"
    if lib.is_symlink() or manifest.is_symlink():
        sys.exit("Refusing symlinked installation directory or manifest")
    previous = json.loads(manifest.read_text()) if manifest.exists() else {}
    if action=="uninstall":
        if not previous:
            return
        if link.is_symlink() and os.readlink(link)==target:
            link.unlink()
        for name in files:
            dest = lib/name
            if not dest.is_symlink() and dest.is_file() and previous.get(name)==digest(dest):
                dest.unlink()
        manifest.unlink()
        if not any(lib.iterdir()):
            lib.rmdir()
        return
    if action!="install":
        sys.exit("Unknown operation")
    if os.path.lexists(link) and not (previous and link.is_symlink() and os.readlink(link)==target):
        sys.exit("Existing launcher is not managed by this installation")
    lib.mkdir(parents=True,exist_ok=True)
    link.parent.mkdir(parents=True,exist_ok=True)
    for name in files:
        dest = lib/name
        if dest.is_symlink() or (dest.exists() and digest(dest)!=previous.get(name)):
            sys.exit("Preserving unmanaged or modified file "+str(dest))
    for name in files:
        dest = lib/name
        origin = source/"cmd/packetforge"/("packetforge.py" if name=="packetforge" else name)
        if name=="VERSION":
            origin = source/name
        data = (commit+"\n").encode() if name=="COMMIT" else origin.read_bytes()
        if dest.exists():
            dest.unlink()
        with dest.open("xb") as f:
            f.write(data)
        dest.chmod(0o755 if name=="packetforge" else 0o644)
    manifest.write_text(json.dumps({name:digest(lib/name) for name in files}))
    if not link.is_symlink():
        link.symlink_to(target)


if __name__=="__main__":
    main(*sys.argv[1:])
