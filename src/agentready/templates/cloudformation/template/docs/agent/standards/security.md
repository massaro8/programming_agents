# Static security baseline

Static rules live in `policies/` and run on every template in `python scripts/project.py check`:
`security.guard` (all templates: S3 baseline, ingress, IAM least privilege and trust),
`workload.guard` (catalog stacks: bounded workload roles only) and `bootstrap.guard`
(`stacks/bootstrap/`: deployment identities). A template's location selects its rule
sets; nothing inside a template can opt out. IAM rules and their exceptions are in
[iam.md](iam.md); CloudFormation and change-set rules in [cloudformation.md](cloudformation.md).

When you claim a security property in documentation or a work record, name the rule or
check that enforces it (for example `iam_role_trust_restricted`); if nothing enforces it,
say so. The bucket TLS rule is template-level: it does not prove that every bucket has an
associated policy covering every ARN, so review per-bucket association explicitly.
`scripts/identifier_scan.py` rejects account IDs, access keys, CI UUIDs, user paths and
names listed in the untracked `.identifier-denylist`. Static checks never authorize a
deployment and cannot prove live account state.
