"""Machine gate: independently commissioned branch, one reviewed request, one write."""
import base64
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import resource
import runpy
import sys

HERE = Path(__file__).resolve().parent
dns = runpy.run_path(str(HERE / "addresses.py"))
launcher = dns["TOOL"]
require = launcher["require"]
REPO = "AshleyHollis/shared-infra"
REPO_ID = 1169025032
BOT = 41898282
LOCK = "dns-policy-v1"
WORKFLOW = ".github/workflows/dns-machine.yml"
CI = ".github/workflows/dns01-tests.yml"
REQUESTS = "dns/isolated/requests"
OPERATIONS = {"storage": ("preview", "create"), "issuer": ("plan", "apply"),
              "addresses": ("address-plan", "address-apply")}
PREFIX = {"storage": "PASS: preview. APPROVED_DIGEST: ",
          "issuer": "PASS: plan. Approval digest: ",
          "addresses": "PASS: three DNS-only A creates. Approval digest: "}
SHA = "[a-f0-9]{40}"
HEX = launcher["HEX"]
FILES = (WORKFLOW, "dns/isolated/machine.py", "dns/isolated/addresses.py",
         "dns/isolated/release.py", "dns/private-pair/main.tf",
         "dns/private-pair/.terraform.lock.hcl")
AUTH = "dns/isolated/authority.json"


def read_json(data):
    return json.loads(data, object_pairs_hook=dns["unique"])


def utc(value):
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.fromisoformat(value[:-1] + "+00:00")


def validate(authority):
    require(type(authority) is dict and set(authority) == {"source", "grants"})
    require(re.fullmatch(SHA, authority["source"]))
    grants = authority["grants"]
    require(type(grants) is dict and grants and set(grants) <= set(OPERATIONS))
    for grant in grants.values():
        require(type(grant) is dict and set(grant) == {"environment_id", "target", "expires"})
        require(type(grant["environment_id"]) is int and grant["environment_id"] > 0)
        require(re.fullmatch(HEX, grant["target"]))
        utc(grant["expires"])
    for key in ("environment_id", "target"):
        require(len(set(g[key] for g in grants.values())) == len(grants))
    return authority


def github(path, body=None):
    """Fixed origin. The only mutation is atomic create, never update/delete/retry."""
    if body is not None:
        require(path == "git/refs")
    connection = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        connection.request("GET" if body is None else "POST", f"/repos/{REPO}/{path}",
                           None if body is None else json.dumps(body),
                           {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                            "Accept": "application/vnd.github+json", "Content-Type": "application/json",
                            "User-Agent": "isolated-policy"})
        with connection.getresponse() as response:
            require(response.status == (200 if body is None else 201))
            require(not response.getheader("Link"))
            return read_json(response.read())
    finally:
        connection.close()


def context(env):
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_RUN_ATTEMPT"] == "1")
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REPOSITORY_ID"] == str(REPO_ID))
    require(env["GITHUB_ACTOR_ID"] == str(BOT) and env["GITHUB_ACTOR"] == "github-actions[bot]")
    require(env["GITHUB_REF"] == "refs/heads/" + LOCK and env["GITHUB_REF_PROTECTED"] == "true")
    require(env["GITHUB_WORKFLOW_REF"] == f"{REPO}/{WORKFLOW}@refs/heads/{LOCK}")
    revision = env["GITHUB_SHA"]
    require(re.fullmatch(SHA, revision) and revision == env["POLICY_SHA"] == env["GITHUB_WORKFLOW_SHA"])
    require(re.fullmatch(SHA, env["CANDIDATE"]) and env["CANDIDATE"] != revision)
    require(not env.get("RUNNER_DEBUG") and re.fullmatch("[1-9][0-9]*", env["GITHUB_RUN_ID"]))
    require(env["GITHUB_JOB"] in ("reserve", "plan", "apply"))


def locked(name):
    rules = github("rules/branches/" + name)
    require({"update", "deletion"} <= {r["type"] for r in rules
            if r["ruleset_source_type"] == "Repository" and r["ruleset_source"] == REPO})


def branch(name, expected):
    data = github("branches/" + name)
    require(data["name"] == name and data["protected"] is True and data["commit"]["sha"] == expected)


def request_at(sha, authority, policy):
    commit = github("commits/" + sha)
    require(commit["sha"] == sha and len(commit["parents"]) == 1)
    change, = commit["files"]
    require(change["status"] == "added")
    name = change["filename"]
    kind, = (k for k in authority["grants"] if name == f"{REQUESTS}/{k}.json")
    file = github(f"contents/{name}?ref={sha}")
    require(file["path"] == name and file["type"] == "file" and file["encoding"] == "base64")
    require(file["sha"] == change["sha"] and 0 < file["size"] <= 512)
    data = base64.b64decode(file["content"].replace("\n", ""), validate=True)
    require(file["size"] == len(data))
    require(read_json(data) == {"policy": policy, "target": authority["grants"][kind]["target"]})
    return kind, change, commit["parents"][0]["sha"]


def reviewed(sha, change, parent):
    # Verify merge and the exact PR head; never accept a check on some newer main.
    linked, = github(f"commits/{sha}/pulls")
    number = linked["number"]
    require(type(number) is int and number > 0)
    pr = github(f"pulls/{number}")
    require(pr["merged"] is True and pr["merge_commit_sha"] == sha and pr["changed_files"] == 1)
    require(pr["base"]["ref"] == "main" and pr["base"]["repo"]["id"] == REPO_ID)
    require(pr["head"]["repo"]["id"] == REPO_ID)
    head = pr["head"]["sha"]
    require(re.fullmatch(SHA, head))
    head_change, = github(f"pulls/{number}/files")
    require(all(change[k] == head_change[k] for k in ("status", "filename", "sha")))
    runs = github(f"actions/workflows/dns01-tests.yml/runs?head_sha={head}&event=pull_request")
    require(runs["total_count"] == 1)
    run, = runs["workflow_runs"]
    require(run["path"] == CI and run["event"] == "pull_request" and run["head_sha"] == head
            and run["head_repository"]["id"] == REPO_ID and run["head_branch"] == pr["head"]["ref"])
    require(re.fullmatch(SHA, parent))
    require(run["display_title"] == f"Isolated release tests / PR {number} / {parent}")
    require(type(run["id"]) is int and run["id"] > 0)
    jobs = github(f"actions/runs/{run['id']}/jobs?filter=latest")
    require(jobs["total_count"] == 1)
    job, = jobs["jobs"]
    require(job["name"] == "offline" and job["run_id"] == run["id"]
            and job["run_attempt"] == run["run_attempt"] and job["head_sha"] == head)
    require(utc(job["completed_at"]) < utc(pr["merged_at"]))
    for result in (run, job):
        require(result["status"] == "completed" and result["conclusion"] == "success")


def environment(name, expected_id):
    path = "environments/" + name
    data = github(path)
    require(data["id"] == expected_id and data["name"] == name and data["can_admins_bypass"] is False)
    require(all(rule["type"] == "branch_policy" for rule in data["protection_rules"]))
    scope = data["deployment_branch_policy"]
    require(scope["custom_branch_policies"] is True and scope["protected_branches"] is False)
    policies = github(path + "/deployment-branch-policies")
    rule, = policies["branch_policies"]
    require(policies["total_count"] == 1 and rule["type"] == "branch" and rule["name"] == LOCK)
    custom = github(path + "/deployment_protection_rules")
    require(custom["total_count"] == 0 and custom["custom_deployment_protection_rules"] == [])


def admit(env, authority):
    context(env)
    validate(authority)
    sha, policy = env["CANDIDATE"], env["POLICY_SHA"]
    branch("main", sha)
    branch(LOCK, policy)
    locked(LOCK)
    kind, change, parent = request_at(sha, authority, policy)
    grant = authority["grants"][kind]
    require(utc(grant["expires"]) > datetime.now(timezone.utc))
    name = "dns-auto-" + kind
    marker = "dns-used-" + kind
    locked(marker)
    reviewed(sha, change, parent)
    environment(name, grant["environment_id"])
    branch("main", sha)
    if env["GITHUB_JOB"] == "reserve":
        # Persist even on cancellation or an ambiguous response.
        ref = "refs/heads/" + marker
        require(datetime.now(timezone.utc) < utc(grant["expires"]))
        receipt = github("git/refs", {"ref": ref, "sha": sha})
        require(receipt["ref"] == ref and receipt["object"]["type"] == "commit"
                and receipt["object"]["sha"] == sha)
    else:
        require(env["KIND"] == kind and env["RELEASE_ENVIRONMENT"] == name)
    branch(marker, sha)
    if env["GITHUB_JOB"] != "reserve":
        # The pre-login check ends here; the final GitHub read may have taken us past expiry.
        require(datetime.now(timezone.utc) < utc(grant["expires"]))
    return kind, name


def perform(env, authority):
    kind, name = admit(env, authority)
    job = env["GITHUB_JOB"]
    grant = authority["grants"][kind]
    if job == "reserve":
        return {"kind": kind, "environment": name}
    pin = env["APPROVED_DIGEST"]
    apply = job == "apply"
    require(re.fullmatch(HEX, pin) if apply else pin == "")
    operation = OPERATIONS[kind][int(apply)]
    params = dict(env, TARGET_DIGEST=grant["target"], EXECUTE="true",
                  REVIEWED_SHA=env["POLICY_SHA"], OPERATION=operation)
    require(datetime.now(timezone.utc) < utc(grant["expires"]))
    if kind == "addresses":
        result = dns["run"](params)
    else:
        result = launcher["run"](kind, params)
    if not apply:
        require(result.startswith(PREFIX[kind]))
        digest = result[len(PREFIX[kind]):]
        require(re.fullmatch(HEX, digest))
        return {"digest": digest}
    if kind == "issuer":
        prefix = "PASS: apply. Delivery pin: "
        require(result.startswith(prefix) and re.fullmatch(HEX, result[len(prefix):]))
        return {"verified": kind, "delivery": result[len(prefix):]}
    expected = {"storage": "PASS: private state container verified.",
                "addresses": "PASS: three DNS-only A records; API readback matched and Terraform reported no drift."}
    require(result == expected[kind])
    return {"verified": kind}


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    mode, = sys.argv[1:]
    authority = read_json((HERE / "authority.json").read_bytes())
    if mode == "check":
        require(os.environ["GITHUB_JOB"] in ("plan", "apply"))
        admit(os.environ, authority)
        return
    require(mode == "execute")
    outputs = perform(os.environ, authority)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="ascii") as out:
        for k, value in outputs.items():
            print(f"{k}={value}", file=out)
    print("PASS: isolated " + os.environ["GITHUB_JOB"] + " verified.")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit("STOP: no confirmed receipt. Reconcile any reservation and write; do not retry.")
