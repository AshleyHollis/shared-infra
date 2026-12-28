"""Run one approved, source-pinned helper. Never publish its files or output."""
import base64
import hashlib
from datetime import datetime, timezone
import http.client
import io
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import zipfile

# Non-secret private source, not an interpreter for workflow inputs. The approved
# component digest covers EVERY byte and the order. No external archive paths.
PINS = {
    "storage": "4d8da68cc36c2d964ab643a103115e2a564d96211e89a3e92a58569829520056",
    "issuer": "e9da7901eee349aa7a4494eddb21135dc3d775837849278ec0aef4ed619063ee",
}
FILES = {
    "storage": ("automation/storage.py", "automation/container.json"),
    "issuer": ("automation/tokens.py", "terraform/main.tf",
               "terraform/.terraform.lock.hcl", "deliver.py"),
}
OPERATIONS = {"storage": ("preview", "create"), "issuer": ("plan", "apply")}
TF_ZIP = "e8bbcefea8015156e04e2a325cde37a0b2fb761728bda548e2fe3b8ad7c18c96"
TF_BINARY = "db2c65aac1a5137ad085729f80e740cbd19fe3385b1e8ceede354e4d0bf9e105"
HEX = r"[a-f0-9]{64}"


def require(ok):
    if not ok:
        raise ValueError("release check failed")


def target(component, env):
    """Reproducible from private metadata. Never include a bearer in the digest."""
    account = env["STATE_ACCOUNT"]
    require(re.fullmatch(r"[a-z0-9]{3,24}", account))
    ids = [env[k] for k in ("ARM_TENANT_ID", "ARM_SUBSCRIPTION_ID", "ARM_CLIENT_ID")]
    require(all(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", v) for v in ids))
    if component == "storage":
        scope = env["AZURE_RESOURCE_GROUP"]
        require(re.fullmatch(r"[a-zA-Z0-9_()-][a-zA-Z0-9_.()-]{0,89}", scope) and not scope.endswith("."))
    else:
        require(component == "issuer")
        pairs = json.loads(env["GENERATIONS"], object_pairs_hook=list)
        require(env["GENERATIONS"].lstrip().startswith("{") and 1 <= len(pairs) <= 2)
        scope = dict(pairs)
        require(len(pairs) == len(scope))
        for label, expiry in scope.items():
            require(re.fullmatch("[a-z][a-z0-9-]{0,23}", label))
            require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", expiry, re.ASCII))
            require(datetime.fromisoformat(expiry[:-1] + "+00:00") > datetime.now(timezone.utc))
    data = [PINS[component], ids, account, scope]
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def unpack(component, encoded, directory):
    require(0 < len(encoded) <= 48 * 1024)
    data = base64.b64decode(encoded, validate=True)
    require(hashlib.sha256(data).hexdigest() == PINS[component])
    sources = json.loads(data)
    require(type(sources) is list and len(sources) == len(FILES[component]))
    for relative, source in zip(FILES[component], sources, strict=True):
        path = directory / relative
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with path.open("x", encoding="utf-8") as out:
            out.write(source)
    return directory / FILES[component][0]


def install_tf(scratch):
    conn = http.client.HTTPSConnection("releases.hashicorp.com", timeout=30)
    try:
        conn.request("GET", "/terraform/1.14.7/terraform_1.14.7_linux_amd64.zip")
        with conn.getresponse() as response:
            require(response.status == 200)
            data = response.read(64 << 20)
    finally:
        conn.close()
    require(hashlib.sha256(data).hexdigest() == TF_ZIP)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        binary = archive.read("terraform")
    require(hashlib.sha256(binary).hexdigest() == TF_BINARY)
    path = scratch / "dns01-tools" / "terraform"
    path.parent.mkdir(mode=0o700)
    path.write_bytes(binary)
    path.chmod(0o700)


def child_environment(component, env, scratch, receipt):
    keys = ["PATH", "GITHUB_SHA", "APPROVED_DIGEST", "STATE_ACCOUNT",
            "ARM_SUBSCRIPTION_ID", "ARM_TENANT_ID"]
    if component == "issuer":
        keys.extend(("TOKEN_MANAGER", "GENERATIONS", "ARM_CLIENT_ID",
                     "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"))
    else:
        keys.extend(("AZURE_RESOURCE_GROUP", "HOME"))
        if env.get("AZURE_CONFIG_DIR"):
            keys.append("AZURE_CONFIG_DIR")
    child = {k: env[k] for k in keys}
    child.update(RUNNER_TEMP=str(scratch), GITHUB_STEP_SUMMARY=str(receipt))
    return child


def result(operation, private):
    # Only a narrowly parsed non-bearer digest can cross the log boundary.
    if operation == "create":
        require(re.fullmatch(r"PASS — verified private container [a-z0-9-]+; no blob data access or role assignments\.\n", private))
        return "PASS: private state container verified."
    field = {"preview": "APPROVED_DIGEST:", "plan": "Approval digest:", "apply": "Delivery pin:"}[operation]
    digest, = re.findall(re.escape(field) + " \x60(" + HEX + ")\x60", private)
    require(private.endswith(digest + "\x60\n"))
    return f"PASS: {operation}. {field} {digest}"


def run(component, env):
    operation = env["OPERATION"]
    first, second = OPERATIONS[component]
    require(operation in (first, second) and env["EXECUTE"] == "true")
    require(not env.get("RUNNER_DEBUG") and env["GITHUB_RUN_ATTEMPT"] == "1")
    require(env["GITHUB_SHA"] == env["REVIEWED_SHA"] and re.fullmatch("[a-f0-9]{40}", env["GITHUB_SHA"]))
    require(target(component, env) == env["TARGET_DIGEST"])
    if component == "issuer":
        require(not env.get("CLOUDFLARE_API_TOKEN"))
        require(re.fullmatch(r"cfut_[A-Za-z0-9_-]{40,251}", env["TOKEN_MANAGER"]))
    pin = env["APPROVED_DIGEST"]
    require(not pin if operation == first else re.fullmatch(HEX, pin))
    with (tempfile.TemporaryDirectory(dir="/dev/shm") as memory,
          tempfile.TemporaryDirectory(dir=env["RUNNER_TEMP"]) as tools):
        work, scratch = Path(memory), Path(tools)
        program = unpack(component, env["DNS01_SOURCE"], work)
        receipt = work / "receipt"
        child = child_environment(component, env, scratch, receipt)
        if component == "issuer":
            install_tf(scratch)
        subprocess.run([sys.executable, "-I", "-B", program, operation], env=child,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, cwd=work, timeout=780)
        return result(operation, receipt.read_text(encoding="utf-8"))


if __name__ == "__main__":
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)
        if sys.argv[1:2] == ["fingerprint"]:
            mode, = sys.argv[2:]
            print(target(mode, os.environ))
        else:
            mode, = sys.argv[1:]
            print(run(mode, os.environ))
    except (Exception, KeyboardInterrupt):
        sys.exit("STOP: no verified receipt. Reconcile before another request. Do not retry.")
