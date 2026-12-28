# DNS-only private addresses

This independent Terraform root manages exactly three **publicly resolvable**
A records below `int.ashleyhollis.com` in the `ashleyhollis.com` zone.
They share a reserved RFC 1918 IPv4 address,
TTL 300, with Cloudflare proxying disabled. Names and address are **public
information after publication**. This is not split DNS or an access control.
No tunnel, ingress, TLS, firewall, Azure resource or application is managed
by this root. It is deliberately outside the automatic deploy workflow.
Do not add it to the shared root or use the shared application's state key.

## Offline review

From this directory with Terraform 1.7+:

```sh
terraform fmt -check
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
terraform test
```

The mock provider uses plan-only tests. No live credentials needed.
Provider installation requires access to the registry or a trusted mirror.

## Three records via GitHub Actions (first publication only)

Merging does not publish records. Use a single writer. Keep the current
backend and label-keyed resource addresses. A pre-existing pair or trio
directly under the zone must never be renamed by applying this root.
Stop on existing state and review a separate migration and recovery plan.
The first-release gate refuses to take over a name, refresh an existing
publication, replace records or delete anything.

1. Complete the network checks in [Operator gate](#operator-gate) for all
   **three** names, including real clients, a forced-address TLS test and
   unrelated existing services. Test private IPv4 DNS answers through the
   actual resolvers first. An off-network lookup can succeed; the site must
   not be reachable from the Internet. Check for overlapping private networks.
   Get explicit approval for **public disclosure** and exclusive ownership.
   Rule out competing writers, delegation, routing rules, wildcard records
   and conflicts with other roots. Verify the dedicated key is unused before
   first use. No import, migration or overwrite. Stop on uncertainty.
2. Use the [isolated workflow](../../.github/workflows/dns01.yml) with its
   [same review and federation requirements](../isolated/README.md#trust-boundary)
   in a **separate** environment `dns-addresses`. Protected main only, no
   self-review or admin bypass, an independent human and a fresh hosted job.
   The Entra identity needs only the address backend operations, including
   leases; verify data access is limited to the intended state (a separate
   key alone does not enforce that). No access to credential state. No
   role grants, account keys or cluster credentials in the job.
3. Set environment-only secrets `ADDRESS_TENANT_ID`, `ADDRESS_SUBSCRIPTION_ID`,
   `ADDRESS_CLIENT_ID` (canonical lowercase UUIDs), `ADDRESS_ZONE_ID` and
   `ADDRESS_INPUT`. The latter is a private JSON object with exactly
   `labels` (two unique single labels), `third_label` (a distinct third)
   and `address` (canonical reserved RFC 1918 IPv4). Supply leaf labels only.
   The fixed suffix is appended by the root and checked independently by
   the plan and readback gates. Bind all three labels and the exact address
   to the reviewed private manifest before calculating the digest. Do not
   commit this file.
   `ADDRESS_TOKEN` must be a dedicated temporary user token with DNS Edit
   and Zone Read for **ashleyhollis.com only**. Do not reuse a management,
   application, renewal or existing shared Terraform credential. Confirm
   there are no same-named secrets at wider scopes.
4. Privately compute `python3 -I -B dns/isolated/addresses.py fingerprint`
   from the reviewed checkout with the input and zone ID as above and
   the three IDs as `ARM_TENANT_ID`, `ARM_SUBSCRIPTION_ID`, `ARM_CLIENT_ID`.
   No token, cloud connection or Terraform needed for that command.
   The digest covers those values, the zone, suffix, root and lock file.
   Calculate it with the same LF bytes as the hosted checkout. Recompute
   after any revision and retire previous grants. It does not attest to
   the operator's rights or the token. Dispatch inputs
   and logs are public. Supply **only** the reviewed current main SHA,
   operation, fingerprints and execution flag. A request with execution
   off validates the request format and revision, not a live plan.
5. Separately authorize `address-plan` with `execute=true`, that
   `reviewed_sha`, the private calculation as `target_digest` and no
   `approved_digest`. This can initialize/lock state. It verifies an active
   zone and no records at the three exact names, the `int` parent, the
   parent wildcard or the zone wildcard. Certificate validation TXT records
   under `_acme-challenge.int` are outside this root.
   Require a successful release step and its review digest, not a green
   request or a skipped job. The digest identifies three concrete A creates
   at this revision, not a portable Terraform plan.
6. Only after reviewing that result and authorizing DNS writes, request
   `address-apply` with the same SHA and target, providing the plan digest
   as `approved_digest`. The workflow reviews a **fresh** plan, rechecks
   conflicts and applies that exact in-memory plan. It requires no drift
   and one matching A per name from the API. Check authoritative answers
   and all client paths independently, then revoke temporary access.
   API prechecks are not atomic with creation. Any error, cancellation
   or missing receipt can mean a partial write: stop, inspect state and
   actual records privately, **do not replay**. Rollback is separate.

Offline: `python3 -I -B dns/isolated/test_addresses.py` from the repository
root, plus the mock Terraform suite above. These tests do not access a zone.

## Operator gate

1. Check that the reviewed private manifest assigns all three names to
   the same reserved address and that this address is still
   assigned to the intended HTTPS listener. Before publication, force
   each hostname to that address and verify the trusted certificate,
   per-host routing, authentication, existing HTTP and recovery paths.
   Verify that the listener has no public route or port forward. Check
   LAN access and each approved remote device separately, including route
   overlap, device restrictions and DNS rebinding protection. Keep
   rebinding protection enabled.
2. Confirm the actual zone, DNS token scope and exclusive state ownership.
   Verify that the address identity can only access its intended state,
   including leases. A separate key does not grant isolation. The existing
   backend uses the key `private-pair.tfstate`. Stop if the approved path
   is unavailable, if another writer exists, or if state predates this release.
   Never grant access implicitly or use storage account keys.
3. After publication, check authoritative answers and actual client resolvers
   for the three intended A records and no unintended AAAA or CNAME. Confirm
   LAN and remote HTTPS again and verify that an unapproved client cannot
   connect. DNS answers disclose the address and do not prove reachability.

## Rollback

Disable application routing first. With the same private inputs and verified
isolated state, create a new saved plan using `terraform plan -destroy` plus
a private input file and a fresh private output path. Require exactly the
three owned deletions, no other changes and fresh owner approval. Apply
only that reviewed plan. Never run destroy from the shared root. Allow for caching, including
negative caching, and historical DNS disclosure.
