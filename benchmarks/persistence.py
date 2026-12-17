"""Only publish fully serialized files. The manifest is the run commit point."""
import datetime
import json
import os
import tempfile
import uuid
from contextlib import contextmanager

from pf_version import VERSION, commit


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def publish(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as f:
        try:
            f.write(json.dumps(data, indent=2, allow_nan=False).encode()+b"\n")
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(f.name, path)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


class Run:
    def __init__(self, args, names):
        self.root = args.output
        self.root.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.info = dict(run_id=uuid.uuid4().hex, started=utc(), completed=None,
                         environment=getattr(args,"environment","unknown"), packetforge_version=VERSION, git_commit=commit(), engines={},
                         validation="pending", trials=[], failure=None, history=[])
        self.inconclusive = False
        self.state("created")
        (self.root/"metadata").mkdir()
        keys = ("environment","network_path","stream_mbps","budget_mbps","configured_ceiling_mbps","arch","interfaces","mode","seconds","repeat","pps","flows","tcp_mbps",
                "percent","forward","no_bpf","monitoring","sample_interval")
        config = {k:getattr(args,k,None) for k in keys}
        publish(self.root/"metadata/configuration.json",dict(config,profiles=names))

    def state(self, name):
        self.info["history"].append(dict(state=name,at=utc()))
        self.info["state"] = name
        publish(self.root/"manifest.json", self.info)

    def trial(self, filename, row, valid):
        row.update(run_id=self.info["run_id"], packetforge_version=VERSION,
                   status="completed" if valid else "inconclusive")
        publish(self.root/filename,row)
        self.info["engines"][row["engine"]] = row.get("engine_version")
        self.info["trials"].append(dict(file=filename,status=row["status"]))
        self.inconclusive |= not valid

    def finish(self, state, reason=None):
        self.info.update(completed=utc(),failure=reason,
                         validation="verified" if state=="completed" else state)
        self.state(state)
        publish(self.root/"summary.json", {k:self.info[k] for k in
                ("run_id","state","started","completed","validation","trials","failure")})


@contextmanager
def execution(args, names):
    run = Run(args,names)
    try:
        run.state("preflight")
        yield run
    except KeyboardInterrupt:
        run.finish("cancelled","operator interrupt")
        raise
    except BaseException as exc:
        # Subprocess errors can include command arguments. Keep the public diagnostic minimal.
        run.finish("failed",type(exc).__name__+" during "+run.info["state"])
        raise
    else:
        run.finish("inconclusive" if run.inconclusive else "completed")


def committed(root, name, row):
    path = root/"manifest.json"
    if not path.exists():
        return "run_id" not in row
    manifest = json.loads(path.read_text())
    return (("environment" not in manifest or manifest["environment"] == row.get("environment","unknown"))
            and manifest.get("state")=="completed" and manifest.get("validation")=="verified"
            and row.get("run_id") and manifest.get("run_id")==row["run_id"]
            and dict(file=name,status="completed") in manifest["trials"])
