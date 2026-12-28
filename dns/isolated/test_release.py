"""Offline only. No live GitHub, provider, cloud or cluster requests."""
import base64
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
gate = runpy.run_path(str(HERE / "gate.py"))
release = runpy.run_path(str(HERE / "release.py"))
SHA = "1" * 40
DIGEST = "2" * 64
NAME = "dns01-storage"


def inputs():
    return dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_RUN_ATTEMPT="1",
                GITHUB_REPOSITORY=gate["REPO"], GITHUB_REPOSITORY_ID="1169025032",
                GITHUB_REF="refs/heads/main", GITHUB_SHA=SHA, REVIEWED_SHA=SHA,
                GITHUB_ACTOR_ID="6480970", OPERATION="preview", EXECUTE="true",
                APPROVED_DIGEST="", TARGET_DIGEST=DIGEST, GITHUB_RUN_ID="900", RELEASE_ENVIRONMENT=NAME,
                RELEASE_ID="12")


class Gate(unittest.TestCase):
    def setUp(self):
        self.env = inputs()
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.output = Path(self.box.name) / "out"
        self.env["GITHUB_OUTPUT"] = str(self.output)
        self.reviewer = {"type": "User", "id": 101}
        self.rule = {"type": "required_reviewers", "prevent_self_review": True, "reviewers": [
            {"type": "User", "reviewer": dict(self.reviewer)}]}
        self.config = {"name": NAME, "id": 12, "can_admins_bypass": False,
                       "deployment_branch_policy": {"custom_branch_policies": True,
                                                    "protected_branches": False},
                       "protection_rules": [self.rule]}
        self.policy = {"type": "branch", "name": "main"}
        self.history = [{"state": "approved", "user": dict(self.reviewer),
                         "environments": [{"name": NAME, "id": 12}]}]
        self.api = {"branches/main": {"name": "main", "protected": True, "commit": {"sha": SHA}},
                    "environments/" + NAME: self.config,
                    "environments/" + NAME + "/deployment-branch-policies":
                    {"total_count": 1, "branch_policies": [self.policy]},
                    "actions/runs/900/approvals": self.history}

    def check(self, step="authorize"):
        function = gate["check"]
        with patch.dict(function.__globals__, github=self.api.__getitem__):
            function(step, self.env)

    def rejects(self, mapping, **changes):
        for key, value in changes.items():
            with self.subTest(key=key, value=value), patch.dict(mapping, {key: value}):
                with self.assertRaises((KeyError, ValueError)):
                    self.check()

    def test_request_only_never_targets_environment(self):
        self.env.update(EXECUTE="false", TARGET_DIGEST="")
        self.api = {"branches/main": {"name": "main", "commit": {"sha": SHA}}}
        with redirect_stdout(io.StringIO()):
            self.check("request")
        self.assertFalse(self.output.exists())
        with self.assertRaises(ValueError):
            self.check()

    def test_review_release(self):
        self.check("request")
        self.assertEqual(self.output.read_text(), "environment=" + NAME + "\nenvironment_id=12\n")
        self.check()

    def test_no_wrong_context(self):
        self.rejects(self.env, GITHUB_EVENT_NAME="push", GITHUB_RUN_ATTEMPT="2", RUNNER_DEBUG="1",
                     GITHUB_REPOSITORY="someone/else", GITHUB_REPOSITORY_ID="9", GITHUB_ACTOR_ID="1",
                     GITHUB_REF="refs/tags/main", REVIEWED_SHA="1" * 39, OPERATION="deliver",
                     APPROVED_DIGEST=DIGEST, TARGET_DIGEST="", RELEASE_ID="13", RELEASE_ENVIRONMENT="dns01-issuer",
                     EXECUTE="True")
        self.rejects(self.api["branches/main"], protected=False, commit={"sha": "3" * 40})

    def test_no_implicit_unrestricted_release(self):
        self.rejects(self.config, can_admins_bypass=True, protection_rules=[], deployment_branch_policy={
            "custom_branch_policies": False, "protected_branches": True})
        self.rejects(self.rule, prevent_self_review=False, reviewers=[], type="wait_timer")
        self.rejects(self.policy, name="*", type="tag")
        self.rejects(self.api["environments/" + NAME + "/deployment-branch-policies"], total_count=2)
        del self.api["environments/" + NAME]
        with self.assertRaises(KeyError):
            self.check("request")
        self.assertFalse(self.output.exists())

    def test_review_must_match(self):
        self.rejects(self.history[0], user={"id": 102}, state="pending",
                     environments=[{"name": NAME, "id": 11}])
        self.rejects(self.history[0]["user"], type="Bot")
        self.rejects(self.rule["reviewers"][0]["reviewer"], id=6480970)
        self.history.append({**self.history[0], "state": "rejected"})
        with self.assertRaises(ValueError):
            self.check()

    def test_only_paired_operations(self):
        for operation, target in gate["TARGET"].items():
            self.assertIn(operation, release["OPERATIONS"][target.removeprefix("dns01-")])
            self.env.update(OPERATION=operation, APPROVED_DIGEST=DIGEST if operation in ("create", "apply") else "")
            self.assertEqual(gate["request"](self.env), target)
            self.env["APPROVED_DIGEST"] = "0" * 63
            with self.assertRaises(ValueError):
                gate["request"](self.env)


class Release(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.env = dict(inputs(), RUNNER_TEMP=self.work.name, STATE_ACCOUNT="test", PATH="/usr/bin",
                        ARM_TENANT_ID="test", ARM_SUBSCRIPTION_ID="test", ARM_CLIENT_ID="test",
                        ACTIONS_ID_TOKEN_REQUEST_URL="test", ACTIONS_ID_TOKEN_REQUEST_TOKEN="test",
                        AZURE_RESOURCE_GROUP="test", HOME=self.work.name, TOKEN_MANAGER="never-print",
                        GENERATIONS="never-print", TF_LOG="TRACE", GH_TOKEN="never-print")
        self.entry = release["run"]
        self.env.update(ARM_TENANT_ID="11111111-1111-1111-1111-111111111111",
                        ARM_SUBSCRIPTION_ID="22222222-2222-2222-2222-222222222222",
                        ARM_CLIENT_ID="33333333-3333-3333-3333-333333333333",
                        GENERATIONS='{"first":"2099-01-01T00:00:00Z"}', TOKEN_MANAGER="cfut_" + "z"*44)
        self.sources = ['import os\nprint("never-print")\n' +
                        'with open(os.environ["GITHUB_STEP_SUMMARY"], "w") as stream:\n' +
                        '    stream.write("never-print\\nAPPROVED_DIGEST: \x60' + DIGEST + '\x60\\n")\n', "{}"]

    def source(self):
        data = json.dumps(self.sources).encode()
        self.env["DNS01_SOURCE"] = base64.b64encode(data).decode("ascii")
        pins = dict(storage=hashlib.sha256(data).hexdigest())
        with patch.dict(release["PINS"], pins):
            self.env["TARGET_DIGEST"] = release["target"]("storage", self.env)
        return patch.dict(release["PINS"], pins)

    def test_target_is_bound_to_identity_scope_and_expiry_not_manager(self):
        fingerprint = release["target"]
        issued = fingerprint("issuer", self.env)
        self.assertEqual(fingerprint("issuer", dict(self.env, TOKEN_MANAGER="other")), issued)
        for key, value in (("ARM_CLIENT_ID", self.env["ARM_TENANT_ID"]), ("STATE_ACCOUNT", "other"),
                           ("GENERATIONS", '{"first":"2099-02-01T00:00:00Z"}')):
            self.assertNotEqual(fingerprint("issuer", {**self.env, key: value}), issued)
        for bad in ("{}", "[]", '{"first":"2000-01-01T00:00:00Z"}',
                    '{"a":"2099-02-01T00:00:00Z","a":"2099-01-01T00:00:00Z"}'):
            with self.assertRaises(ValueError):
                fingerprint("issuer", dict(self.env, GENERATIONS=bad))
        with self.source(), patch.object(subprocess, "run") as call:
            self.env["AZURE_RESOURCE_GROUP"] = "other"
            with self.assertRaises(ValueError):
                self.entry("storage", self.env)
            call.assert_not_called()

    def test_real_subprocess_redacted_and_removed(self):
        with self.source():
            self.assertEqual(self.entry("storage", self.env), "PASS: preview. APPROVED_DIGEST: " + DIGEST)
        self.assertEqual(list(Path(self.work.name).iterdir()), [])

    def test_incomplete_or_changed_source_never_runs(self):
        with self.source(), patch.object(subprocess, "run") as run:
            self.env["DNS01_SOURCE"] = base64.b64encode(b'["changed","{}"]').decode()
            for component in ("issuer", "storage"):
                self.env["OPERATION"] = "preview" if component == "storage" else "plan"
                self.env["TARGET_DIGEST"] = release["target"](component, self.env)
                with self.assertRaises(ValueError):
                    self.entry(component, self.env)
            run.assert_not_called()

    def test_child_isolation(self):
        for component in ("issuer", "storage"):
            env = release["child_environment"](component, self.env, Path("/unused"), Path("sink"))
            self.assertTrue({"GH_TOKEN", "DNS01_SOURCE", "TF_LOG", "GITHUB_ENV"}.isdisjoint(env))
            self.assertEqual("TOKEN_MANAGER" in env, component == "issuer")
            self.assertEqual("ACTIONS_ID_TOKEN_REQUEST_TOKEN" in env, component == "issuer")
            self.assertEqual("HOME" in env, component == "storage")

    def test_no_output_on_failure(self):
        self.sources[0] += 'raise SystemExit("never-print")\n'
        with self.source(), self.assertRaises(subprocess.CalledProcessError):
            self.entry("storage", self.env)

    def test_receipts(self):
        for op, field in (("plan", "Approval digest:"), ("apply", "Delivery pin:"), ("preview", "APPROVED_DIGEST:")):
            message = "not-for-log " + field + " \x60" + DIGEST + "\x60\n"
            self.assertEqual(release["result"](op, message), f"PASS: {op}. {field} {DIGEST}")
            for error in (message + message, "", message + "extra", message.replace(DIGEST, "not-for-log")):
                with self.assertRaises(ValueError):
                    release["result"](op, error)
        create = "PASS — verified private container sample; no blob data access or role assignments.\n"
        self.assertNotIn("sample", release["result"]("create", create))

    def test_manual_only(self):
        wf = (HERE.parents[1] / ".github/workflows/dns01.yml").read_text()
        trigger = wf.split("\non:\n")[1].split("\npermissions:")[0]
        self.assertEqual([l for l in trigger.splitlines() if l.startswith("  ") and l[2:3] != " "],
                         ["  workflow_dispatch:"])
        self.assertIn("default: false", trigger)
        for bad in ("self-hosted", "upload-artifact", "terraform-reusable", "secrets: inherit",
                    "pull_request_target", "workflow_run:", "actions/cache", "secrets.CLOUDFLARE"):
            self.assertNotIn(bad, wf)
        self.assertEqual(wf.count("id-token: write"), 1)
        self.assertEqual(wf.count("runs-on: ubuntu-24.04"), 2)
        self.assertIn("needs: request", wf)
        self.assertIn("gate.py authorize", wf)
        self.assertEqual(wf.count("secrets.DNS01_TEMPORARY_MANAGER"), 1)


if __name__ == "__main__":
    unittest.main()
