# DNS-only private addresses

This independent Terraform root manages two (optionally three) **publicly resolvable**
A records in ashleyhollis.com. They share a reserved RFC 1918 IPv4 address,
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

This is an alternative to the two-record manual procedure below, **not** a
second owner for the same state. No dispatch on merge. Do not use this
operation to expand an already deployed pair: reconcile existing state and
records separately. The first-release gate refuses to take over a name,
refresh an existing publication, replace records or delete anything.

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
   and `address` (canonical reserved RFC 1918 IPv4). Do not commit this file.
   `ADDRESS_TOKEN` must be a dedicated temporary user token with DNS Edit
   and Zone Read for **ashleyhollis.com only**. Do not reuse a management,
   application, renewal or existing shared Terraform credential. Confirm
   there are no same-named secrets at wider scopes.
4. Privately compute `python3 -I -B dns/isolated/addresses.py fingerprint`
   from the reviewed checkout with the input and zone ID as above and
   the three IDs as `ARM_TENANT_ID`, `ARM_SUBSCRIPTION_ID`, `ARM_CLIENT_ID`.
   No token, cloud connection or Terraform needed for that command.
   The digest covers those values, the zone name, root and lock file; it
   does not attest to the operator's rights or the token. Dispatch inputs
   and logs are public. Supply **only** the reviewed current main SHA,
   operation, fingerprints and execution flag. A request with execution
   off validates the request format and revision, not a live plan.
5. Separately authorize `address-plan` with `execute=true`, that
   `reviewed_sha`, the private calculation as `target_digest` and no
   `approved_digest`. This can initialize/lock state. It verifies an active
   zone and no records for the three exact names or the zone wildcard.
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

The manual example here is the original **two-label** path. Use the
separate reviewed workflow above for initial three-label publication.

1. Confirm the address reservation, authorized clients, source filtering,
   HTTPS with valid SNI, and absence of any Internet route to the service,
   including IPv6, port forwards, tunnels and remote proxies. Verify the
   resolver accepts private answers; do not disable rebinding protection.
2. Check the zone ID in Cloudflare and check both exact names for existing
   records (including AAAA and CNAME), conflicts with other Terraform roots,
   wildcard routing, and redirects. Stop on conflicts. This root does not
   take over or import existing records. Verify separate state ownership:
   the existing Azure storage account and container, key
   `private-pair.tfstate`, **not** the automatic deployment's state. Confirm
   the approved OIDC identity already has the required Entra blob data
   access. The backend does not request storage account keys. Stop if that
   access is unavailable; never grant permissions implicitly or fall back
   to a storage account key.
3. After authorization to access live state, use an isolated private operator
   workspace, an approved OIDC session and a zone-scoped Cloudflare DNS token
   in `CLOUDFLARE_API_TOKEN`. Supply the zone ID as `TF_VAR_zone_id`. Supply
   `labels` (two distinct literal single labels) and `address` via a reviewed
   private tfvars JSON file outside this repository. Do not put actual inputs,
   provider logs, saved plans or state in PRs, CI artifacts or chat.
4. From here, with `INPUTS` an absolute path to that file and `PLAN` a fresh
   private path outside the checkout:

   ```sh
   umask 077
   terraform init -reconfigure -input=false -lockfile=readonly
   terraform plan -input=false -var-file="$INPUTS" -out="$PLAN"
   terraform show "$PLAN"
   ```

   On first rollout require exactly two creates and zero other changes;
   independently review both FQDNs, address, zone, type, TTL and proxy flag.
   Stop on drift, replacement or unrelated resources. **Merge is not approval
   to apply.** Record the reviewed commit and `sha256sum "$PLAN"` privately.
   Obtain explicit owner permission for that exact saved plan and public
   disclosure. Recheck the digest before running `terraform apply "$PLAN"`.
   If the outcome is uncertain, reconcile actual records and state before
   doing anything further. Do not replay a potentially completed apply.
5. Verify DNS from authoritative and client resolvers, check there is no
   unintended AAAA or CNAME, and test LAN-only HTTPS. A DNS answer does not
   prove reachability or isolation.

## Rollback

Disable application routing first. With the same private inputs and verified
isolated state, create a new saved plan using `terraform plan -destroy` plus
the same input and output flags. Require exactly the owned deletions (two or three as verified),
no other changes, fresh owner approval and application of that reviewed plan
only. Never run destroy from the shared root. Allow for caching, including
negative caching, and historical DNS disclosure.
