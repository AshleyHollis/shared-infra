"""Fail closed before targeting an environment, then check the actual release."""
import http.client
import json
import os
from pathlib import Path
import re
import sys

REPO = "AshleyHollis/shared-infra"
OWNER = 6480970
TARGET = {"preview": "dns01-storage", "create": "dns01-storage",
          "plan": "dns01-issuer", "apply": "dns01-issuer"}
# Address releases use the checked-in root, not either private source pack.
ADDRESS_OPERATIONS = ("address-plan", "address-apply")


def require(valid):
    if not valid:
        raise ValueError("invalid release")


def github(endpoint):
    connection = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        connection.request("GET", f"/repos/{REPO}/{endpoint}", headers={
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "Accept": "application/vnd.github+json", "User-Agent": "isolated-release",
        })
        with connection.getresponse() as response:
            require(response.status == 200)
            return json.load(response)
    finally:
        connection.close()


def request(env):
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_RUN_ATTEMPT"] == "1")
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REPOSITORY_ID"] == "1169025032")
    require(env["GITHUB_ACTOR_ID"] == str(OWNER) and env["GITHUB_REF"] == "refs/heads/main")
    require(not env.get("RUNNER_DEBUG") and env["EXECUTE"] in ("true", "false"))
    require(env["REVIEWED_SHA"] == env["GITHUB_SHA"] and re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]))
    target = env["TARGET_DIGEST"]
    require(re.fullmatch("[0-9a-f]{64}", target) if env["EXECUTE"] == "true" else not target)
    operation = env["OPERATION"]
    pin = env["APPROVED_DIGEST"]
    require(not pin if operation in ("preview", "plan", "address-plan") else re.fullmatch("[0-9a-f]{64}", pin))
    return "dns-addresses" if operation in ADDRESS_OPERATIONS else TARGET[operation]


def protection(target):
    path = "environments/" + target
    env = github(path)
    require(env["name"] == target and type(env["id"]) is int and env["id"] > 0)
    require(env["can_admins_bypass"] is False)
    scope = env["deployment_branch_policy"]
    require(scope["custom_branch_policies"] is True and scope["protected_branches"] is False)
    policies = github(path + "/deployment-branch-policies")
    branch, = policies["branch_policies"]
    require(policies["total_count"] == 1 and branch["type"] == "branch" and branch["name"] == "main")
    rule, = (r for r in env["protection_rules"] if r["type"] == "required_reviewers")
    require(rule["prevent_self_review"] is True)
    reviewers = set()
    for row in rule["reviewers"]:
        who = row["reviewer"]
        require(row["type"] == "User" and who["type"] == "User" and type(who["id"]) is int)
        require(who["id"] > 0 and who["id"] != OWNER)
        reviewers.add(who["id"])
    require(reviewers)
    return env["id"], reviewers


def check(stage, env):
    target = request(env)
    require(stage in ("request", "authorize"))
    branch = github("branches/main")
    require(branch["name"] == "main" and branch["commit"]["sha"] == env["GITHUB_SHA"])
    if env["EXECUTE"] == "false":
        require(stage == "request")
        print("Request format and current revision only. No release, credential or cloud checks.")
        return
    require(branch["protected"] is True)
    environment_id, reviewers = protection(target)
    if stage == "request":
        # Never implicitly create a missing, unprotected environment.
        with Path(env["GITHUB_OUTPUT"]).open("a", encoding="ascii") as out:
            print("environment=" + target, file=out)
            print("environment_id=" + str(environment_id), file=out)
        return
    require(target == env["RELEASE_ENVIRONMENT"] and str(environment_id) == env["RELEASE_ID"])
    run = env["GITHUB_RUN_ID"]
    require(re.fullmatch("[1-9][0-9]*", run))
    history = github(f"actions/runs/{run}/approvals")
    decision, = (a for a in history if any(
        item["name"] == target and item["id"] == environment_id for item in a["environments"]))
    require(decision["state"] == "approved" and decision["user"]["id"] in reviewers)
    require(decision["user"]["type"] == "User")


if __name__ == "__main__":
    try:
        step, = sys.argv[1:]
        check(step, os.environ)
    except (Exception, KeyboardInterrupt):
        sys.exit("STOP: verify the dispatch, protected main, environment restrictions and approval.")
