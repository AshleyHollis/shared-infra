# Isolated DNS-01 issuer

[Unattended release](AUTOMATION.md) uses a locked, independently commissioned
policy. It does not approve or change any of the human-gated operations below.
Never enable two writers for the same target.

[Manual workflow](../../.github/workflows/dns01.yml). No deployment on
merge. The normal Deploy, Kubernetes and reusable Terraform workflows are
not participants: they use different identities and may persist plans.
Never copy a token, state, a saved plan, a private target or its source
files into this repository, an input, a comment, an artifact or a log.

## Trust boundary

* Only the owner can request release, at the independently reviewed
  current main revision, on attempt one. A request with `execute=false`
  only validates the request and current revision. Leave `target_digest`
  empty in that case. It does not test live access.
* Before activation, protect main, workflow edits and environment
  administration. Review effective rules; the API's protected flag alone
  cannot prove their strength. Use separate environments for state and issuance:
  `dns01-storage` and `dns01-issuer`. Require just the exact custom
  branch policy `main` (no tags), individual human reviewers distinct from
  the owner, prevent self-review and turn off administrator bypass. The
  workflow checks protection before scheduling and after approval, including
  environment ID, current main and reviewer identity. No owner-only fallback.
  If a second authorized reviewer is unavailable, stop.
* Fresh GitHub-hosted Linux workers only. Disable debugging, untrusted hooks
  and caches. No credentials or routing to a private Kubernetes API here.
  Configure a separate Entra application per environment with the actual
  exact environment subject, GitHub issuer and Azure token-exchange audience.
  Verify subject customizations, repository identity and all workflows able
  to use that subject. No wildcard/PR trust, shared principal, key-based
  access, IAM administration or subscription-wide grants.
* Storage gets only temporary management-plane access for an incremental
  single-container deployment and what-if on a separately approved dedicated
  account. Require private, encrypted StorageV2, TLS, no shared key or
  anonymous blobs, versioning, soft deletion, bounded retention and recovery.
  Verify inherited access, reachability and exclusive ownership independently.
  Azure what-if does not make create atomic. No storage data grants here.
* Issuer gets only the dedicated container data access required for Terraform
  state including leases. **Every state version contains plaintext credentials**.
  The provider manager is short-lived, separate from any existing Terraform
  credential and from the limited token being created. Revoke temporary access
  after use. A separate private reader handles delivery.

## Address publication is a separate release

For the optional [three-record address workflow](../private-pair/README.md),
use a third environment, `dns-addresses`, with the **same** review, branch,
and identity controls. Its operations are `address-plan` and `address-apply`.
It uses the checked-in address root and its own limited state identity,
not a source pack, issuer state or token manager. Neither certificate
operation publishes addresses. The remaining steps here apply only to
storage and credential issuance.

## Source and review contract

Use environment-only secrets (no repository or organization fallbacks)
`DNS01_TENANT_ID`, `DNS01_SUBSCRIPTION_ID`, `DNS01_CLIENT_ID`,
`DNS01_STATE_ACCOUNT` and `DNS01_SOURCE`. Storage also needs
`DNS01_RESOURCE_GROUP`; issuer needs `DNS01_GENERATIONS` (one or two
labels mapped to future whole-second UTC expiries) and
`DNS01_TEMPORARY_MANAGER`. Verify there are no collisions in other scopes.
Keep identifiers private even though they are not bearers.

`DNS01_SOURCE` is confidential **code only**, not a credential. A private
release owner supplies just the applicable reviewed component (base64 of a
compact, ordered JSON array of UTF-8 source strings). No cross-repository
access key is needed. [The launcher](release.py) checks a fixed SHA-256
before parsing or writing files, uses fixed names in memory and rejects
substitutions. Review both the private code and the public pin before
changing either. The public repository alone cannot authorize or reproduce
the private component. Private stdout, stderr and summaries stay off Actions.
Only the operation and non-bearer review fingerprints are reported. Never
execute the helpers on a shared or untrusted worker.

To check target intent **privately**, run `python3 -I -B dns/isolated/release.py
fingerprint storage` or `fingerprint issuer` at the reviewed SHA. Use only
private metadata in the process environment: `ARM_TENANT_ID`,
`ARM_SUBSCRIPTION_ID`, `ARM_CLIENT_ID`, `STATE_ACCOUNT` and
`AZURE_RESOURCE_GROUP` or `GENERATIONS` respectively. No Azure session
or manager token is required. Independently match that fingerprint to
`target_digest` in the dispatch before approving. The job checks the same
metadata and source pin before starting the helper.

## One approved operation at a time

Select main, set `reviewed_sha`, operation, `target_digest`, and explicitly
enable execution only after authorization. Inputs and logs are public.
A skipped release or a green request alone is not a successful operation.

1. **preview**: check an empty target, recovery settings and exactly one
   container create. Review the fingerprint and scope privately.
2. **create**: same revision and target, supply that preview's digest as
   `approved_digest`. Verify actual access and state isolation independently.
   No role grants, state initialization or token issuance in this operation.
3. **plan**: review the desired expiry, single allowed zone, DNS Write and
   Zone Read only. One addition, optionally retaining one unchanged prior
   generation; no import, delete, replacement or drift. May initialize state.
4. **apply**: same SHA, target and generations, supply the reviewed plan
   digest. Only a newly built matching plan in private memory may be applied.
   Require a no-change refresh, independently check the actual grants and
   retain the non-bearer delivery pin. No live DNS, certificate or workload
   operation here.

On any uncertain write or missing receipt, stop. Reconcile via the authorized
operator, never retry automatically. Delivery, rollback and eventual
retirement are separate. Test offline: `python3 -I -B dns/isolated/test_release.py`
and `actionlint .github/workflows/dns01.yml`.
