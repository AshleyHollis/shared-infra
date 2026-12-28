"""First publication only. No credentials, private inputs or Terraform output on stdout."""
import hashlib
import http.client
from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import re
import resource
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "private-pair"
TOOL = runpy.run_path(str(HERE / "release.py"))
require = TOOL["require"]
AZURE = ("ARM_TENANT_ID", "ARM_SUBSCRIPTION_ID", "ARM_CLIENT_ID")
ZONE = "ashleyhollis.com"
SUFFIX = "int." + ZONE
FILES = ("main.tf", ".terraform.lock.hcl")


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items))
    return obj


def inputs(env):
    values = json.loads(env["ADDRESS_INPUT"], object_pairs_hook=unique)
    require(isinstance(values, dict) and set(values) == {"labels", "third_label", "address"})
    require(isinstance(values["labels"], list) and len(values["labels"]) == 2)
    labels = [*values["labels"], values["third_label"]]
    require(all(isinstance(name, str) and re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", name)
                for name in labels) and len(set(labels)) == 3)
    ip = IPv4Address(values["address"])
    require(str(ip) == values["address"] and any(ip in IPv4Network(cidr)
            for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    require(re.fullmatch("[0-9a-f]{32}", env["ADDRESS_ZONE_ID"]))
    values["zone_id"] = env["ADDRESS_ZONE_ID"]
    ids = [env[key] for key in AZURE]
    require(all(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", v) for v in ids))
    files = [hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in FILES]
    return values, fingerprint("dns-only", ZONE, SUFFIX, files, ids, values)


def cloudflare(path, token):
    connection = http.client.HTTPSConnection("api.cloudflare.com", timeout=15)
    try:
        connection.request("GET", "/client/v4/zones/" + path, headers={
            "Authorization": "Bearer " + token, "Accept": "application/json"})
        with connection.getresponse() as response:
            require(response.status == 200)
            data = json.load(response, object_pairs_hook=unique)
            require(data["success"] is True and not data.get("errors"))
            return data
    finally:
        connection.close()


def check_records(values, token, *, published=False):
    zone_id = values["zone_id"]
    zone = cloudflare(zone_id, token)["result"]
    require(zone["id"] == zone_id and zone["name"] == ZONE and zone["status"] == "active")
    # Keep the original zone wildcard check and reject delegation or wildcard
    # ownership at the new parent. Do not adopt records or edit the parent.
    sites = [label + "." + SUFFIX for label in (*values["labels"], values["third_label"])]
    for name in ["*." + ZONE, SUFFIX, "*." + SUFFIX, *sites]:
        path = zone_id + "/dns_records?" + urlencode({"name.exact": name})
        response = cloudflare(path, token)
        records = response["result"]
        require(isinstance(records, list) and response["result_info"]["total_count"] == len(records))
        if published and name in sites:
            record, = records
            require(record["type"] == "A" and record["name"] == name and record["ttl"] == 300
                    and record["content"] == values["address"] and record["proxied"] is False)
        else:
            require(not records)


def review(plan, values, revision, target):
    require(plan["terraform_version"] == "1.14.7" and plan["format_version"] == "1.2")
    require(plan["applyable"] is True and plan["complete"] is True and plan["errored"] is False)
    require(not any(plan.get(key) for key in ("resource_drift", "deferred_changes", "action_invocations",
                                               "output_changes")))
    require(plan["checks"] and all(c["status"] == "pass" for c in plan["checks"]))
    labels = {*values["labels"], values["third_label"]}
    require(len(labels) == 3 and len(plan["resource_changes"]) == 3)
    expected = {}
    for item in plan["resource_changes"]:
        label = item["index"]
        require(label in labels and label not in expected and item["mode"] == "managed")
        require(item["provider_name"] == "registry.terraform.io/cloudflare/cloudflare")
        require(item["type"] == "cloudflare_dns_record" and item["name"] == "private_pair")
        require(item["address"] == f'cloudflare_dns_record.private_pair["{label}"]')
        change = item["change"]
        require(change["actions"] == ["create"] and change["before"] is None)
        require(not (item.get("previous_address") or item.get("deposed") or change.get("importing")))
        fields = {"content": values["address"], "name": label + "." + SUFFIX, "type": "A",
                  "ttl": 300, "proxied": False, "zone_id": values["zone_id"]}
        after = change["after"]
        require(after["proxied"] is False and all(after[key] == value for key, value in fields.items()))
        require(not after.get("id") and not any(change["after_unknown"].get(k) for k in fields))
        expected[label] = fields
    return fingerprint("publish-three", revision, target, expected)


def execute(tf, env, values, target):
    op, pin = env["OPERATION"], env["APPROVED_DIGEST"]
    require(op in ("address-plan", "address-apply"))
    require(not pin if op == "address-plan" else re.fullmatch(TOOL["HEX"], pin))
    token = env["ADDRESS_TOKEN"]
    require(re.fullmatch(r"cfut_[A-Za-z0-9_-]{40,251}", token))
    check_records(values, token)
    tf("init", "-lockfile=readonly", "-input=false")
    tf("plan", "-input=false", "-out=private.plan")
    approval = review(tf("show", "-json", "private.plan"), values, env["GITHUB_SHA"], target)
    if op == "address-plan":
        return "PASS: three DNS-only A creates. Approval digest: " + approval
    require(approval == pin)
    check_records(values, token)
    tf("apply", "-input=false", "private.plan")
    tf("plan", "-input=false", "-detailed-exitcode")
    check_records(values, token, published=True)
    return "PASS: three DNS-only A records; API readback matched and Terraform reported no drift."


def run(env):
    require(env["EXECUTE"] == "true" and env["GITHUB_RUN_ATTEMPT"] == "1" and not env.get("RUNNER_DEBUG"))
    require(env["REVIEWED_SHA"] == env["GITHUB_SHA"] and re.fullmatch("[a-f0-9]{40}", env["GITHUB_SHA"]))
    values, target = inputs(env)
    require(env["TARGET_DIGEST"] == target)
    with (TemporaryDirectory(dir="/dev/shm") as ram,
          TemporaryDirectory(dir=env["RUNNER_TEMP"]) as tools):
        work, scratch = Path(ram), Path(tools)
        TOOL["install_tf"](scratch)
        for filename in FILES:
            (work / filename).write_bytes((ROOT / filename).read_bytes())
        (work / "sites.auto.tfvars.json").write_text(json.dumps(values))
        # No inherited CLI flags, credentials, tracing, provider endpoints or caches.
        child = {k: env[k] for k in (*AZURE, "ACTIONS_ID_TOKEN_REQUEST_URL",
                                     "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "PATH")}
        child.update(HOME=ram, TF_DATA_DIR=str(scratch / "data"), CHECKPOINT_DISABLE="1",
                     TF_IN_AUTOMATION="true", ARM_USE_OIDC="true", ARM_USE_AZUREAD="true")
        binary = scratch / "dns01-tools" / "terraform"

        def tf(*args):
            args_env = child.copy()
            if args[0] in ("plan", "apply"):
                args_env["CLOUDFLARE_API_TOKEN"] = env["ADDRESS_TOKEN"]
            show = args[0] == "show"
            result = subprocess.run([binary, *args], env=args_env, cwd=work, check=True,
                                    stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=150,
                                    stdout=subprocess.PIPE if show else subprocess.DEVNULL)
            if show:
                return json.loads(result.stdout, object_pairs_hook=unique)

        return execute(tf, env, values, target)


if __name__ == "__main__":
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)
        if sys.argv[1:] == ["fingerprint"]:
            print(inputs(os.environ)[1])
        else:
            require(sys.argv[1:] == ["release"])
            print(run(os.environ))
    except (Exception, KeyboardInterrupt):
        sys.exit("STOP: no verified DNS receipt. Reconcile privately before any retry.")
