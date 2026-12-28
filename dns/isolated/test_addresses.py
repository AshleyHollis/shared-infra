"""Offline regression tests for first publication. No credentials or network."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
dns = runpy.run_path(str(HERE / "addresses.py"))
gate = runpy.run_path(str(HERE / "gate.py"))
ZONE_ID = "1" * 32
SHA = "2" * 40
SITES = ("first", "second", "third")
INPUT = dict(labels=list(SITES[:2]), third_label=SITES[2], address="192.168.250.12")
SECRET = "cfut_" + "synthetic" * 6


def record(name):
    return dict(name=name + ".int.ashleyhollis.com", zone_id=ZONE_ID, type="A",
                ttl=300, content=INPUT["address"], proxied=False)


QUERIES = ["*.ashleyhollis.com", "int.ashleyhollis.com", "*.int.ashleyhollis.com",
           *(record(n)["name"] for n in SITES)]


def plan():
    items = [dict(address=f'cloudflare_dns_record.private_pair["{label}"]',
                  provider_name="registry.terraform.io/cloudflare/cloudflare",
                  mode="managed", type="cloudflare_dns_record", name="private_pair", index=label,
                  change=dict(actions=["create"], before=None, after=record(label),
                              after_unknown={"id": True})) for label in SITES]
    return dict(terraform_version="1.14.7", format_version="1.2", applyable=True, complete=True,
                errored=False, checks=[{"status": "pass"}], resource_changes=items)


class Addresses(unittest.TestCase):
    def setUp(self):
        self.env = dict(ADDRESS_INPUT=json.dumps(INPUT), ADDRESS_ZONE_ID=ZONE_ID,
                        OPERATION="address-plan", APPROVED_DIGEST="", ADDRESS_TOKEN=SECRET,
                        GITHUB_SHA=SHA, REVIEWED_SHA=SHA, EXECUTE="true", GITHUB_RUN_ATTEMPT="1")
        self.env.update({key: "a12fc123-1234-1234-1234-123456781234" for key in dns["AZURE"]})
        self.values, self.target = dns["inputs"](self.env)
        self.env["TARGET_DIGEST"] = self.target
        self.zone = dict(name=dns["ZONE"], id=ZONE_ID, status="active")
        self.records = {}
        self.tf = []
        self.queries = []

    def api(self, path, token):
        self.assertEqual(token, SECRET)
        if path == ZONE_ID:
            return {"result": self.zone}
        parts = urlsplit(path)
        self.assertEqual(parts.path, ZONE_ID + "/dns_records")
        name, = parse_qs(parts.query)["name.exact"]
        self.queries.append(name)
        records = self.records.get(name, [])
        return {"result": records, "result_info": {"total_count": len(records)}}

    def execute(self, *, wrong_readback=False, concurrent=False):
        def tf(*args):
            self.tf.append(args[0])
            if args[0] == "show":
                if concurrent:
                    self.records[record("second")["name"]] = [{"type": "AAAA"}]
                return plan()
            if args[0] == "apply":
                self.assertEqual(args, ("apply", "-input=false", "private.plan"))
                self.records = {record(n)["name"]: [record(n)] for n in SITES}
                if wrong_readback:
                    self.records[record("third")["name"]][0]["proxied"] = True

        with patch.dict(dns["check_records"].__globals__, cloudflare=self.api):
            return dns["execute"](tf, self.env, self.values, self.target)

    def test_private_inputs_and_pin(self):
        for change in (dict(labels=["one"]), dict(third_label=None), dict(labels=["x", "x"]), dict(third_label="first"),
                       dict(third_label="*"), dict(third_label="a.b"), dict(third_label="-x"),
                       dict(third_label="X"), dict(third_label="x\n"), dict(address="8.8.8.8"),
                       dict(address="127.0.0.1"), dict(address="192.168.0.1/32"), dict(extra=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                dns["inputs"](dict(self.env, ADDRESS_INPUT=json.dumps({**INPUT, **change})))
        with self.assertRaises(ValueError):
            dns["inputs"](dict(self.env, ADDRESS_INPUT=json.dumps(INPUT)[:-1] + ',"labels":[]}'))
        for change in (dict(ADDRESS_ZONE_ID="3"*32), dict(ARM_TENANT_ID="1"*8+"-1234-1234-1234-"+"1"*12),
                       dict(ADDRESS_INPUT=json.dumps(dict(INPUT, third_label="different"))),
                       dict(ADDRESS_INPUT=json.dumps(dict(INPUT, address="10.1.2.3")))):
            self.assertNotEqual(self.target, dns["inputs"](dict(self.env, **change))[1])
        self.assertEqual(self.target, dns["inputs"](dict(self.env, ADDRESS_TOKEN=""))[1])

    def test_only_three_known_creates(self):
        def review(p):
            return dns["review"](p, self.values, SHA, self.target)
        p = plan()
        expected = review(p)
        p["resource_changes"].reverse()
        self.assertEqual(review(p), expected)
        for target, changes in (
                (p, dict(applyable=False, complete=False, errored=True, checks=[{"status": "unknown"}],
                         resource_drift=[{}], deferred_changes=[{}], output_changes={"x": {}},
                         resource_changes=p["resource_changes"][:2])),
                (p["resource_changes"][0], dict(provider_name="other", previous_address="other",
                                               mode="data", index="first", address="wrong")),
                (p["resource_changes"][0]["change"], dict(actions=["delete", "create"], before={},
                                                          importing={"id": "other"}, after_unknown={"ttl": True})),
                (p["resource_changes"][0]["change"]["after"],
                 dict(ttl=1, zone_id="2"*32, name="wrong", content="10.0.0.9", type="CNAME", proxied=True))):
            for field, value in changes.items():
                with self.subTest(field=field), patch.dict(target, {field: value}), self.assertRaises(ValueError):
                    review(p)

    def test_old_input_and_parent_zone_plan_rejected(self):
        pair = dict(INPUT)
        del pair["third_label"]
        with self.assertRaises(ValueError):
            dns["inputs"](dict(self.env, ADDRESS_INPUT=json.dumps(pair)))
        candidate = plan()
        for item in candidate["resource_changes"]:
            item["change"]["after"]["name"] = item["index"] + ".ashleyhollis.com"
        with self.assertRaises(ValueError):
            dns["review"](candidate, self.values, SHA, self.target)

    def test_zone_and_record_conflict(self):
        for field, value in (("id", "2"*32), ("name", "example.com"), ("status", "pending")):
            with patch.dict(self.zone, {field: value}), self.assertRaises(ValueError):
                self.execute()
        for name in QUERIES:
            for kind in ("CNAME", "NS"):
                with self.subTest(name=name, kind=kind), patch.dict(self.records, {name: [{"type": kind}]}):
                    with self.assertRaises(ValueError):
                        self.execute()
        self.assertFalse(self.tf)

    def test_first_publication_and_no_replay(self):
        pin = self.execute().split()[-1]
        self.assertEqual(self.tf, ["init", "plan", "show"])
        self.assertEqual(self.queries, QUERIES)
        self.env.update(OPERATION="address-apply", APPROVED_DIGEST=pin)
        self.assertIn("no drift", self.execute())
        self.assertEqual(self.tf[3:], ["init", "plan", "show", "apply", "plan"])
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(self.tf.count("apply"), 1)

    def test_stale_or_late_conflict_never_writes(self):
        pin = self.execute().split()[-1]
        self.env.update(OPERATION="address-apply", APPROVED_DIGEST=pin)
        for change in (dict(GITHUB_SHA="3"*40), dict(APPROVED_DIGEST="0"*64), dict(OPERATION="apply")):
            with patch.dict(self.env, change), self.assertRaises(ValueError):
                self.execute()
        with self.assertRaises(ValueError):
            self.execute(concurrent=True)
        self.assertNotIn("apply", self.tf)

    def test_bad_readback_is_not_success_or_retry(self):
        pin = self.execute().split()[-1]
        self.env.update(OPERATION="address-apply", APPROVED_DIGEST=pin)
        with self.assertRaises(ValueError):
            self.execute(wrong_readback=True)
        self.assertEqual(self.tf.count("apply"), 1)

    def test_no_unreviewed_target_or_credential_leak(self):
        for change in (dict(EXECUTE="false"), dict(GITHUB_RUN_ATTEMPT="2"), dict(RUNNER_DEBUG="1"),
                       dict(REVIEWED_SHA="0"*40), dict(TARGET_DIGEST="0"*64)):
            with self.subTest(key=list(change)), self.assertRaises(ValueError):
                dns["run"](dict(self.env, **change))
        result = subprocess.run([sys.executable, "-I", "-B", HERE / "addresses.py", "release"],
                                env=dict(self.env, ADDRESS_INPUT=SECRET), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("STOP:"))
        self.assertNotIn(SECRET, result.stderr)

    def test_distinct_review_gate(self):
        common = dict(self.env, GITHUB_ACTOR_ID=str(gate["OWNER"]), GITHUB_EVENT_NAME="workflow_dispatch",
                      GITHUB_REPOSITORY=gate["REPO"], GITHUB_REPOSITORY_ID="1169025032", GITHUB_REF="refs/heads/main")
        for operation, pin in (("address-plan", ""), ("address-apply", "2"*64)):
            request = dict(common, OPERATION=operation, APPROVED_DIGEST=pin)
            self.assertEqual(gate["request"](request), "dns-addresses")
            with self.assertRaises(ValueError):
                gate["request"](dict(request, APPROVED_DIGEST="" if pin else "1"*64))
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "out"
                api = {"branches/main": dict(name="main", protected=True, commit={"sha": SHA})}
                with patch.dict(gate["check"].__globals__, github=api.__getitem__), self.assertRaises(KeyError):
                    gate["check"]("request", dict(request, GITHUB_OUTPUT=str(out)))
                self.assertFalse(out.exists())

    def test_dispatch_only_and_environment_scoped(self):
        workflow = (HERE.parents[1] / ".github/workflows/dns01.yml").read_text()
        self.assertIn("on:\n  workflow_dispatch:", workflow)
        for excluded in ("\n  pull_request:", "\n  push:", "\n  schedule:", "upload-artifact", "self-hosted"):
            self.assertNotIn(excluded, workflow)
        self.assertLess(workflow.index("gate.py authorize"), workflow.index("secrets.ADDRESS_TOKEN"))
        step = workflow.split("if: needs.request.outputs.environment == 'dns-addresses'")[1]
        self.assertIn("addresses.py release", step)
        self.assertNotIn("DNS01_", step)
        self.assertEqual(workflow.count("secrets.ADDRESS_TOKEN"), 1)


if __name__ == "__main__":
    unittest.main()
