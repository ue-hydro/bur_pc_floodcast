"""Where the two machines are: read from hosts.json next to this file (not in git; see
hosts.example.json). No user name, host name, path or account is written in the scripts."""
import json
from pathlib import Path

_F = Path(__file__).resolve().parent / "hosts.json"
if not _F.is_file():
    raise SystemExit(f"{_F} is missing: copy hosts.example.json to hosts.json and fill it in")
_C = json.loads(_F.read_text())
_SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20"]

KHROM = _SSH + ["-p", str(_C["server"]["port"]), _C["server"]["ssh"]]     # forecast server
DEUC = _SSH + [_C["cluster"]["ssh"]]                                       # GPU cluster
SERVER_DATA = _C["server"]["data"].rstrip("/")     # .../operational/<domain> (has cycles/ and cache/)
ROOT = _C["cluster"]["root"].rstrip("/")           # folder of the 2 m runs on the cluster
ACCOUNT = _C["cluster"]["account"]
