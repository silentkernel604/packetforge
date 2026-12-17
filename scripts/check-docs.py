"""Check tracked relative links and parse machine-readable configuration."""
import json
import re
import subprocess
from pathlib import Path
import yaml
from jsonschema import Draft202012Validator

schema=json.loads(Path("benchmarks/trial-v1.schema.json").read_text())
Draft202012Validator.check_schema(schema)
for name in subprocess.check_output(["git","ls-files"],text=True).splitlines():
    path=Path(name)
    if path.suffix==".md":
        for link in re.findall(r'\]\(([^) ]+)\)',path.read_text()):
            if not link.startswith(("https:","http:","#","mailto:")):
                assert (path.parent/link.split("#")[0]).exists(), (name,link)
    if path.suffix==".json" and not name.endswith("/invalid/corrupt.json"):
        data=json.loads(path.read_text())
        if "fixtures/trials/valid/" in name:
            Draft202012Validator(schema).validate(data)
    if path.suffix in (".yml",".yaml"):
        yaml.safe_load(path.read_text())
print("Local links, JSON, schemas and YAML checked")
