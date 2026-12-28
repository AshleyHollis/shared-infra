# Unattended isolated releases

A one-time authority on a locked branch admits an exact target until a UTC
deadline. A **request-only PR** selects that grant. A normal code merge
does not deploy. No approval click, copied plan, API server or reviewer App
is needed per run. This is a separate, explicitly commissioned alternative;
the original workflow and its human gates remain unchanged.

## Commissioning (separate deployment authority)

1. Reconcile previous writes and prohibit concurrent writers. Use only the
   reviewed [isolated storage and issuer](README.md) and [address](../private-pair/README.md)
   prerequisites and target fingerprint commands. Retain their separate
   identities, restricted state, exact zone, private source pins, trusted
   recovery and pre-publication access tests. Do not use the general Deploy
   workflow, existing environment, shared credentials or plans. No role grants
   or credential loading by this code. The hosted issuer does not deliver to
   the private cluster.
2. Keep main protected by PR; require independent code review of the exact
   revisions. Enable repository rulesets with **no bypass**, restricting
   updates and deletion of each of `dns-policy-v1`, `dns-used-storage`,
   `dns-used-issuer`, `dns-used-addresses`. Allow the initial reservation
   creation only. Keep the policy branch absent until trusted commissioning;
   protect its creation against other writers. Confirm no shadow tags,
   prior reservations, broad identities or unrelated jobs on the sealed ref.
   Runtime checks effective locks; only administrators can verify bypass lists.
3. Create only the necessary environments `dns-auto-storage`,
   `dns-auto-issuer`, `dns-auto-addresses`. Each must have **only** an exact
   custom branch rule for `dns-policy-v1`, no tags or administrator bypass.
   Never remove existing protection to satisfy a check. Use environment-only
   secrets as in the original workflow, separate environment-bound OIDC
   subjects and identities, no repository-level fallbacks. Verify the
   effective isolation before credentials are enabled. Never put secrets,
   account details, addresses or plans in a public commit.
4. On the reviewed source commit, build the policy from an independently
   authorised JSON manifest outside Git. Exact keys: `source` (full reviewed
   source commit), `grants` (only approved components among `storage`,
   `issuer`, `addresses`). Each grant contains only the positive integer
   `environment_id`, the approved 64-character lowercase `target` fingerprint,
   and `expires` (UTC YYYY-MM-DDTHH:MM:SSZ, admission deadline). No wildcard
   grants. Each permits its checked preview and matching write, not an
   arbitrary plan. These non-secret metadata will be public.
   Run `python3 -I -B dns/isolated/seal.py build MANIFEST NEW_DIRECTORY`.
   Independently check the exact seven-file export with `verify` instead of
   `build`. Publish **only** those seven regular files as one orphan commit
   on `dns-policy-v1` under authorised setup. Never branch from main; it
   contains unrelated workflows. Check out and compare the published tree
   (without .git), branch locks, target grants and environments, then set
   repository variable `DNS_MACHINE_REVISION` to that exact policy commit.
   Leave it unset to disable new admission. In-flight writes require separate
   reconciliation. Do not repoint locked refs.
5. Keep workflows pinned, trusted and debug off. The main request job needs
   only job-local Actions write for same-repository workflow dispatch; only
   the reservation job has Contents write for the fixed create-only ref.
   Both have no cloud access. Verify policy-branch checkout, custom branch
   restrictions, Actions permissions and the Actions bot identity before use.
   OIDC and secret access are exclusive to the protected plan/apply jobs.
   Keep repository, policy, environment and identity administration separate
   from untrusted proposal writers.

## GitOps request

On an authorised release branch, generate the single new file with
`python3 -I -B dns/isolated/seal.py intent MANIFEST COMPONENT POLICY_SHA dns/isolated/requests/COMPONENT.json`
(substitute names and create the directory first). Its only fields are public
policy SHA and target digest. Use a same-repository PR, reviewed independently
and squash-merged after the exact head passes isolated CI. Do not combine
changes. Use the authorised GitHub publisher (not a workflow's GITHUB_TOKEN)
to open and merge the request PR so both PR and push events fire. The
request job uses its own short-lived GITHUB_TOKEN for the supported
workflow_dispatch event only. If the tested PR base changed or the check
completed after merge, no reservation is admitted. No other push triggers the requester. The request job only dispatches
the locked workflow, not a release. No direct owner dispatch or rerun.

The policy checks the actual merge, one-file PR, passing test job, main,
locks, scope and expiry. It reserves a permanent `dns-used-COMPONENT` ref
atomically before cloud access. New workers recheck admission, validate the
scoped plan, rebuild it and require its matching digest before a write.
Accept only a successful locked-branch run with reserve, plan, apply and
the verified receipt job. The issuer receipt includes the non-bearer delivery
pin; use it only with an independently authorised private executor and matching
state. The pin is metadata, not a credential or proof of live permissions.

First provisioning only, one request per component. Do not start the next
until the preceding result and external prerequisites hold. On any ambiguity,
stop: preserve the reservation, inspect actual state and recover under separate
authority. Never automatically retry, delete a marker, adopt a resource, or
revoke an existing credential. No automatic rollback or live DNS, certificate
or cluster change from merging the implementation. Test offline with
`python3 -I -B dns/isolated/test_machine.py`.
