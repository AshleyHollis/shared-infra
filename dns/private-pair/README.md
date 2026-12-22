# Manual DNS-only address pair

This independent Terraform root manages exactly two **publicly resolvable**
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

## Operator gate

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
the same input and output flags. Require exactly the two owned deletions,
no other changes, fresh owner approval and application of that reviewed plan
only. Never run destroy from the shared root. Allow for caching, including
negative caching, and historical DNS disclosure.
