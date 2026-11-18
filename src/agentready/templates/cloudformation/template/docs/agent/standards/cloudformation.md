# CloudFormation and deployment standard

Scope: templates under `stacks/`, `stacks/catalog.conf`, `scripts/deploy.sh`,
`scripts/cfn_lib.sh` and `scripts/bootstrap.sh`. Project ADRs take precedence when they
record a reviewed exception.

## Structure

- One template per stack in `stacks/<domain>/<component>.yaml`; one extension (`.yaml`).
- `stacks/catalog.conf` is the only deployment manifest: `stage stack-id template
  environments trigger`. Order is stage then row; prerequisites first.
- A new row starts with environments `-` (deploys nothing). Enable it in a separate,
  reviewed commit after validation.
- `stacks/bootstrap/` holds the deployment identities. It is never listed in the catalog
  (the loader rejects it) and is deployed only by `scripts/bootstrap.sh`.
- Configuration sources: environment from the deployment environment, account/role ARNs
  from CI variables (checked against STS), region from `deployment/environments.conf`,
  stack inputs from same-named upstream outputs or template defaults. There is no
  separate parameter-values directory.

## Mandatory rules

| Rule | Check |
| --- | --- |
| Stateful resources: `DeletionPolicy` and `UpdateReplacePolicy` `Retain`; S3 encryption, public access block, versioning, TLS-only bucket policy | Guard `bucket_controls`, `storage_tls_policy` |
| No unrestricted ingress | Guard `scoped_ingress` |
| No `Export`/`Fn::ImportValue`: wire stacks by same-named outputs | `template_checks.py` TPL-01 |
| No literal account IDs or `arn:aws:`; use pseudo parameters | `template_checks.py` TPL-02 |
| Template body ≤ 51,200 bytes | catalog loader |
| No `Transform`/macros, nested stacks or `AWS::Serverless::*` resources (invisible to static checks) | `template_checks.py` TPL-05 |
| Deploy only through change sets; Remove, Import, replacement (`True`/`Conditional`), `Dynamic`, `SyncWithActual`, nested stacks and non-resource changes are refused | `inspect_change_set`, engine tests on recorded change-set JSON |
| Automatic runs execute additions only; `Modify` needs a separately reviewed exact change-set ARN | `deploy.sh` |
| Every selected stack's parameters resolve **before** the first change set (preflight) | `deploy.sh` preflight, engine tests |
| An access error is never read as "stack absent" | `stack_status` |

The preflight prevents known configuration failures from leaving a half-applied run. It
is **not** a transaction: CloudFormation has no multi-stack atomicity, and a later stack
can still fail while executing. Stop, inspect AWS, and fix forward.

## Recommendations

- `EnvironmentName` parameter on every catalog template, without `Default` in new
  templates; tag resources with project and environment.
- Classify stacks `auto` (additive, low risk) or `manual` (stateful, IAM-heavy,
  replacement-prone). Stateful stacks: `manual`, plus a stack policy and termination
  protection applied by the operator.
- Logical IDs in PascalCase; an output consumed downstream has the parameter's name.
- Record replacement-sensitive properties in resource `Metadata`.

## Bootstrap procedure

1. Edit `stacks/bootstrap/deployment-identities.yaml` (replace the OIDC placeholder once).
2. `python scripts/project.py check` (includes the bootstrap static checks).
3. Operator: `bash scripts/bootstrap.sh plan <env> --authorize-plan`, review the printed
   change set, then `bash scripts/bootstrap.sh apply <env> <arn> --authorize-execution <arn>`.
   `deploy <env> --authorize-deploy` does both without a pause; choose per project.
4. Copy the output role ARNs into the CI variables of that deployment environment.

Plan and apply both run the static preflight; apply also refuses a change set whose
template or parameters differ from the current ones.

## Anti-patterns

- Recreating parameter-value files as a second input source.
- Adding IAM for the pipeline in a catalog stack instead of the bootstrap.
- Deploying from a workstation with the CI role.
