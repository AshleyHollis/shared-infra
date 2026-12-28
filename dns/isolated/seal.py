"""Prepare a minimal independent policy tree locally; no remote, ref or credential writes."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
gate = runpy.run_path(str(HERE / "machine.py"))
require = gate["require"]


def snapshot(authority, root=ROOT):
    gate["validate"](authority)
    sha = authority["source"]

    def git(*args):
        return subprocess.run(["git", *args], cwd=root, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True).stdout

    require(git("rev-parse", "--verify", "HEAD").decode().strip() == sha)
    for grant in authority["grants"].values():
        require(datetime.now(timezone.utc) < gate["utc"](grant["expires"]))
    files = {}
    for name in gate["FILES"]:
        listing = git("ls-tree", sha, "--", name)
        require(listing.startswith(b"100644 blob ") and listing.endswith(b"\t" + name.encode() + b"\n"))
        files[name] = git("show", f"{sha}:{name}")
        require(files[name] == (Path(root) / name).read_bytes())
    files[gate["AUTH"]] = (json.dumps(authority, sort_keys=True, separators=(",", ":")) + "\n").encode()
    return files


def write(destination, files):
    destination.mkdir(mode=0o700)  # never merge into a checkout
    for name, data in files.items():
        path = destination / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)


def verify(tree, files):
    actual = {}
    for path in tree.rglob("*"):
        require(not path.is_symlink())
        if not path.is_dir():
            require(path.is_file())
            actual[path.relative_to(tree).as_posix()] = path.read_bytes()
    require(actual == files)


def intent(component, revision, authority):
    require(re.fullmatch(gate["SHA"], revision) and revision != authority["source"])
    grant = gate["validate"](authority)["grants"][component]
    require(datetime.now(timezone.utc) < gate["utc"](grant["expires"]))
    return json.dumps({"policy": revision, "target": grant["target"]}, sort_keys=True) + "\n"


if __name__ == "__main__":
    try:
        command, manifest, *args = sys.argv[1:]
        value = gate["read_json"](Path(manifest).read_bytes())
        if command == "intent":
            component, revision, file = args
            text = intent(component, revision, value)
            with Path(file).open("x", encoding="ascii") as out:
                out.write(text)
        else:
            require(command in ("build", "verify"))
            path, = args
            tree = Path(path)
            files = snapshot(value)
            if command == "build":
                write(tree, files)
            verify(tree, files)
        print("PASS: local " + command + " only. Nothing published or activated.")
    except (Exception, KeyboardInterrupt):
        sys.exit("STOP: check the reviewed source, grant and clean destination. Do not publish partial output.")
