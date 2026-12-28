"""Offline admission and launch tests. No live API, credential, workflow or ref."""
import base64
from datetime import datetime, timezone
from copy import deepcopy
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
seal = runpy.run_path(str(HERE / "seal.py"))
gate = seal["gate"]
SHA = "a" * 40
POLICY = "b" * 40
HEAD = "c" * 40
BLOB = "d" * 40
TARGET = "1" * 64
PIN = "2" * 64
DELIVERY = "3" * 64
LOCK = gate["LOCK"]
REPO = gate["REPO"]
REPO_ID = gate["REPO_ID"]
STOP = (ValueError, KeyError, TypeError)


def setup(kind):
    authority = {"source": "e"*40, "grants": {kind: {
        "environment_id": 353, "target": TARGET, "expires": "2099-01-01T00:00:00Z"}}}
    env = dict(GITHUB_REPOSITORY=REPO, GITHUB_REPOSITORY_ID=str(REPO_ID),
               GITHUB_ACTOR_ID=str(gate["BOT"]), GITHUB_ACTOR="github-actions[bot]",
               GITHUB_REF="refs/heads/" + LOCK, GITHUB_REF_PROTECTED="true",
               GITHUB_SHA=POLICY, GITHUB_WORKFLOW_SHA=POLICY, POLICY_SHA=POLICY,
               GITHUB_WORKFLOW_REF=f"{REPO}/{gate['WORKFLOW']}@refs/heads/{LOCK}",
               GITHUB_RUN_ID="584", GITHUB_EVENT_NAME="workflow_dispatch",
               GITHUB_JOB="reserve", GITHUB_RUN_ATTEMPT="1", CANDIDATE=SHA)
    request = seal["intent"](kind, POLICY, authority).encode()
    name = f"dns/isolated/requests/{kind}.json"
    change = dict(status="added", filename=name, sha=BLOB)
    repo = {"id": REPO_ID}
    pr = dict(merged=True, merged_at="2026-12-28T00:30:00Z", merge_commit_sha=SHA,
              changed_files=1, base=dict(ref="main", repo=repo),
              head=dict(sha=HEAD, ref="feature", repo=repo.copy()))
    environment = "dns-auto-" + kind
    rules = [dict(type=t, ruleset_source=REPO, ruleset_source_type="Repository")
             for t in ("update", "deletion")]
    run = dict(id=1234, head_sha=HEAD, head_branch="feature", head_repository=repo.copy(),
               display_title="Isolated release tests / PR 42 / " + "e"*40,
               run_attempt=1, status="completed", conclusion="success", path=gate["CI"], event="pull_request")
    job = dict(name="offline", run_id=1234, run_attempt=1, head_sha=HEAD, status="completed",
               completed_at="2026-12-28T00:29:59Z", conclusion="success")
    path = "environments/" + environment
    data = {"branches/main": dict(name="main", protected=True, commit={"sha": SHA}),
            "branches/" + LOCK: dict(name=LOCK, protected=True, commit={"sha": POLICY}),
            "rules/branches/" + LOCK: rules,
            "rules/branches/dns-used-" + kind: deepcopy(rules),
            "commits/" + SHA: dict(sha=SHA, parents=[dict(sha="e"*40)], files=[change]),
            f"commits/{SHA}/pulls": [dict(number=42)],
            "pulls/42": pr, "pulls/42/files": [change.copy()],
            f"contents/{name}?ref={SHA}": dict(path=name, type="file", size=len(request), sha=BLOB,
                                               encoding="base64", content=base64.b64encode(request).decode()),
            f"actions/workflows/dns01-tests.yml/runs?head_sha={HEAD}&event=pull_request":
                dict(total_count=1, workflow_runs=[run]),
            "actions/runs/1234/jobs?filter=latest": dict(total_count=1, jobs=[job]),
            path: dict(id=353, name=environment, can_admins_bypass=False, protection_rules=[{"type": "branch_policy"}],
                       deployment_branch_policy=dict(custom_branch_policies=True, protected_branches=False)),
            path + "/deployment-branch-policies": dict(total_count=1, branch_policies=[dict(type="branch", name=LOCK)]),
            path + "/deployment_protection_rules": dict(total_count=0, custom_deployment_protection_rules=[])}
    return authority, env, data


class Gate(unittest.TestCase):
    def setUp(self):
        self.initial("storage")
        self.fn = gate["perform"]
        patcher = patch.dict(self.fn.__globals__, github=self.api)
        patcher.start()
        self.addCleanup(patcher.stop)

    def initial(self, kind):
        self.kind = kind
        self.auth, self.env, self.data = setup(kind)
        self.writes = []
        self.marker = "dns-used-" + kind
        self.name = "dns-auto-" + kind

    def api(self, path, body=None):
        if body is None:
            return self.data[path]
        self.assertEqual(path, "git/refs")
        self.assertEqual(body, {"sha": SHA, "ref": "refs/heads/" + self.marker})
        if self.writes:
            raise ValueError("already reserved")
        self.writes.append(body)
        self.data["branches/" + self.marker] = dict(name=self.marker, protected=True, commit={"sha": SHA})
        return {"ref": body["ref"], "object": {"type": "commit", "sha": SHA}}

    def execute(self):
        return self.fn(self.env, self.auth)

    def reserve(self):
        self.assertEqual(self.execute(), {"kind": self.kind, "environment": self.name})
        self.env.update(GITHUB_JOB="plan", KIND=self.kind, RELEASE_ENVIRONMENT=self.name, APPROVED_DIGEST="")

    def rejects(self, mapping, **changes):
        for key, value in changes.items():
            with self.subTest(key=key, value=value), patch.dict(mapping, {key: value}), self.assertRaises(STOP):
                self.execute()
        self.assertFalse(self.writes)

    def test_jobs_and_event(self):
        self.rejects(self.env, GITHUB_ACTOR_ID="6480970", GITHUB_ACTOR="owner", GITHUB_REF="refs/heads/main",
                     GITHUB_REPOSITORY="other/repo", GITHUB_REPOSITORY_ID="1", RUNNER_DEBUG="1",
                     GITHUB_SHA=HEAD, POLICY_SHA="", GITHUB_WORKFLOW_SHA=SHA, GITHUB_WORKFLOW_REF="other",
                     GITHUB_REF_PROTECTED="false", GITHUB_RUN_ATTEMPT="2", GITHUB_EVENT_NAME="push",
                     GITHUB_JOB="release", GITHUB_RUN_ID="0", CANDIDATE=POLICY)

    def test_authority(self):
        self.rejects(self.auth, grants={}, source="unknown", extra=True)
        grant = self.auth["grants"]["storage"]
        self.rejects(grant, target="f"*64, environment_id=True, expires="2020-12-01T12:00:00Z", token="unexpected")
        self.rejects(self.auth["grants"], addresses=grant, unknown=grant)

    def test_branch_and_lock_changes(self):
        for branch in ("main", LOCK):
            self.rejects(self.data["branches/" + branch], protected=False, name="other", commit={"sha": HEAD})
        for key in ("rules/branches/" + LOCK, "rules/branches/" + self.marker):
            self.rejects(self.data, **{key: self.data[key][1:]})

    def test_single_request_file_and_trusted_pr(self):
        commit = self.data["commits/" + SHA]
        self.rejects(commit, sha=HEAD, parents=[{}, {}], files=commit["files"] * 2)
        self.rejects(commit["files"][0], status="modified", filename="arbitrary", sha=HEAD)
        self.rejects(self.data["pulls/42"], merged=False, merge_commit_sha=POLICY, changed_files=2)
        self.rejects(self.data["pulls/42"]["head"], repo=dict(id=999), ref="other")
        self.rejects(self.data["pulls/42/files"][0], sha=HEAD, status="modified")
        self.rejects(self.data, **{f"commits/{SHA}/pulls": []})

    def test_untrusted_file(self):
        info = self.data[f"contents/dns/isolated/requests/storage.json?ref={SHA}"]
        self.rejects(info, type="symlink", encoding="text", size=513, content="AA==")
        for body in [b"{}", b'{"policy":"unknown"}', b'{"a":1,"a":2}',
                     json.dumps(dict(policy=POLICY,target=TARGET,approved_digest=PIN)).encode()]:
            with patch.dict(info, content=base64.b64encode(body).decode(), size=len(body)), self.assertRaises(STOP):
                self.execute()
        self.assertFalse(self.writes)

    def test_ci(self):
        ci = self.data[f"actions/workflows/dns01-tests.yml/runs?head_sha={HEAD}&event=pull_request"]
        self.rejects(ci, total_count=2)
        self.rejects(ci["workflow_runs"][0], head_sha=SHA, event="push", status="queued",
                     head_branch="other", path="other.yml", conclusion="failure")
        job = self.data["actions/runs/1234/jobs?filter=latest"]["jobs"][0]
        self.rejects(job, head_sha=SHA, name="skip", run_id=1, run_attempt=2, conclusion="skipped")

    def test_wrong_pr_stale_base_and_late_results(self):
        ci = self.data[f"actions/workflows/dns01-tests.yml/runs?head_sha={HEAD}&event=pull_request"]
        run = ci["workflow_runs"][0]
        self.rejects(run, display_title=run["display_title"].replace("42", "43"))
        self.rejects(self.data["commits/" + SHA], parents=[dict(sha=HEAD)])
        job = self.data["actions/runs/1234/jobs?filter=latest"]["jobs"][0]
        for stamp in ("2026-12-28T00:30:00Z", "2026-12-28T00:31:00Z", ""):
            self.rejects(job, completed_at=stamp)

    def test_expiry_during_admission(self):
        stamps = iter([datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc)])

        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return next(stamps)

        with patch.dict(self.fn.__globals__, datetime=Clock), self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.writes)

    def test_expiry_during_final_marker_read(self):
        self.reserve()

        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return cls(2099 if read_marker else 2026, 1, 1, tzinfo=tz)

        def read(path, body=None):
            nonlocal read_marker
            if path == "branches/" + self.marker:
                read_marker = True
            return self.api(path, body)

        # The check before login calls admit directly, not perform.
        with patch.dict(self.fn.__globals__, datetime=Clock, github=read):
            for job in ("plan", "apply"):
                read_marker = False
                with self.subTest(job=job), patch.dict(self.env, GITHUB_JOB=job):
                    with self.assertRaises(ValueError):
                        gate["admit"](self.env, self.auth)
                    self.assertTrue(read_marker)
        self.assertEqual(len(self.writes), 1)

    def test_existing_or_unsafe_environment(self):
        key = "environments/" + self.name
        self.rejects(self.data[key], name="production", id=999, can_admins_bypass=True,
                     protection_rules=[dict(type="required_reviewers")])
        self.rejects(self.data[key]["deployment_branch_policy"], custom_branch_policies=False, protected_branches=True)
        policies = self.data[key + "/deployment-branch-policies"]
        self.rejects(policies["branch_policies"][0], name="main", type="tag")
        self.rejects(policies, total_count=2, branch_policies=[])
        self.rejects(self.data[key + "/deployment_protection_rules"], total_count=1)
        del self.data[key]
        with self.assertRaises(KeyError):
            self.execute()
        self.assertFalse(self.writes)

    def test_replay_and_unknown_reservation(self):
        first = self.api
        def disconnected(path, body=None):
            result = first(path, body)
            if body is not None:
                raise ConnectionError
            return result
        with patch.dict(self.fn.__globals__, github=disconnected), self.assertRaises(ConnectionError):
            self.execute()
        self.env.update(GITHUB_RUN_ID="735")
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(len(self.writes), 1)

    def test_recheck_before_cloud(self):
        for key, value in (("KIND","issuer"), ("RELEASE_ENVIRONMENT","production"), ("APPROVED_DIGEST",PIN)):
            self.initial("storage")
            self.reserve()
            with patch.dict(self.env,{key:value}), self.assertRaises(STOP):
                self.execute()
        self.reserve_against_changed_state()

    def reserve_against_changed_state(self):
        self.initial("storage")
        self.reserve()
        self.env.update(GITHUB_JOB="apply", APPROVED_DIGEST=PIN)
        def no_call(*args):
            self.fail("disallowed request reached cloud")
        with patch.dict(gate["launcher"], run=no_call):
            for key in ("branches/main", "branches/" + self.marker, "branches/" + LOCK):
                with patch.dict(self.data[key]["commit"], sha=HEAD), self.assertRaises(ValueError):
                    self.execute()
            with patch.dict(self.auth["grants"]["storage"], expires="2000-01-01T00:00:00Z"), self.assertRaises(ValueError):
                self.execute()

    def test_all_components_fresh_digest_and_receipt(self):
        for kind, pair in gate["OPERATIONS"].items():
            self.initial(kind)
            self.reserve()
            calls = []
            def run(*args):
                env = args[-1]
                calls.append(env["OPERATION"])
                self.assertEqual(env["TARGET_DIGEST"], TARGET)
                self.assertEqual(env["REVIEWED_SHA"], POLICY)
                self.assertEqual(env["EXECUTE"], "true")
                if len(calls) == 1:
                    self.assertEqual(env["APPROVED_DIGEST"], "")
                    return gate["PREFIX"][kind] + PIN
                self.assertEqual(env["APPROVED_DIGEST"], PIN)
                return {"storage":"PASS: private state container verified.",
                        "issuer":"PASS: apply. Delivery pin: " + DELIVERY,
                        "addresses":"PASS: three DNS-only A records; API readback matched and Terraform reported no drift."}[kind]
            with patch.dict(gate["launcher"],run=run), patch.dict(gate["dns"],run=run):
                digest = self.execute()["digest"]
                self.env.update(GITHUB_JOB="apply", APPROVED_DIGEST=digest)
                receipt = self.execute()
                self.assertEqual(receipt["verified"], kind)
                self.assertEqual(receipt.get("delivery"), DELIVERY if kind == "issuer" else None)
                self.assertEqual(calls, list(pair))
                self.assertEqual(len(self.writes), 1)

    def test_empty_or_ambiguous_result(self):
        self.reserve()
        for bad in ["", PIN, gate["PREFIX"]["storage"] + PIN + "\nextra"]:
            with patch.dict(gate["launcher"], run=lambda *_: bad), self.assertRaises(ValueError):
                self.execute()
        self.env.update(GITHUB_JOB="apply", APPROVED_DIGEST=PIN)
        with patch.dict(gate["launcher"], run=lambda *_: "PASS: unknown"), self.assertRaises(ValueError):
            self.execute()


class Packaging(unittest.TestCase):
    def test_minimal_tree(self):
        with TemporaryDirectory() as tmp:
            tree = Path(tmp) / "policy"
            authority, _, _ = setup("issuer")
            files = {path: (ROOT / path).read_bytes() for path in gate["FILES"]}
            files[gate["AUTH"]] = json.dumps(authority).encode()
            seal["write"](tree, files)
            seal["verify"](tree, files)
            with self.assertRaises(FileExistsError):
                seal["write"](tree, files)
            (tree / "unexpected").touch()
            with self.assertRaises(ValueError):
                seal["verify"](tree, files)
            copy = runpy.run_path(str(tree / "dns/isolated/machine.py"))
            self.assertEqual(copy["launcher"]["PINS"], gate["launcher"]["PINS"])
            self.assertEqual([k for k in files if k.startswith(".github/")], [gate["WORKFLOW"]])

    def test_no_privilege_on_request(self):
        yaml = (ROOT / gate["WORKFLOW"]).read_text()
        submit, reserve = yaml.split("\n  reserve:\n")
        reservation, privileged = reserve.split("\n  plan:\n")
        self.assertIn("actions: write", submit)
        self.assertIn("contents: write", reservation)
        for part in (submit,reservation):
            self.assertNotIn("secrets.", part)
            self.assertNotIn("id-token:", part)
            self.assertNotIn("    environment: $", part)
        self.assertNotIn("checkout@", submit)
        self.assertIn("github.sha == vars.DNS_MACHINE_REVISION", reserve)
        self.assertNotIn("contents: write", privileged)
        self.assertNotIn("actions: write", privileged)
        self.assertIn("needs.plan.outputs.digest", privileged)
        for value in ("self-hosted", "upload-artifact", "workflow_run:", "pull_request_target", "secrets: inherit"):
            self.assertNotIn(value, yaml)

    def test_missing_authority_no_output(self):
        with TemporaryDirectory() as tmp:
            # Standalone trust check: no cloud or GitHub variables provided.
            result = subprocess.run([sys.executable, "-I", "-B", HERE / "machine.py", "execute"],
                cwd=tmp, env={"SECRET": "never-print-this"}, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            self.assertTrue(result.stderr.startswith(b"STOP:"))
            self.assertNotIn(b"never-print-this",result.stderr)

    def test_pr_is_only_a_request(self):
        # An actual request PR must add just its one public, non-credential pointer.
        for path in (HERE / "requests").glob("*.json"):
            self.assertIn(path.stem, gate["OPERATIONS"])
            self.assertFalse(path.is_symlink())
            self.assertLessEqual(path.stat().st_size, 512)
            value = gate["read_json"](path.read_bytes())
            self.assertEqual(set(value), {"policy", "target"})
            self.assertRegex(value["policy"], r"^[a-f0-9]{40}$")
            self.assertRegex(value["target"], r"^[a-f0-9]{64}$")


if __name__ == "__main__":
    unittest.main()
