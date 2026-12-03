# Infrastructure engineering contract

## Defaults and ownership

`stacks/<domain>/` groups resources by responsibility. Only storage is generated;
create IAM, network or compute domains when a real responsibility needs them.
`stacks/catalog.conf` determines order, independently of folder names. In Hybrid,
these assets live beneath the `infrastructure` directory; scripts and governance stay at the
repository root. The JSON declarations under `docs/infrastructure/` remain optional local inspection
examples; they are not a second deployment input source.

Bitbucket runs a credential-free validation step (digest-pinned Python image, pinned
cfn-lint, checksum-verified Guard, `python scripts/project.py check`) before every step
that deploys; deployment steps use the AWS CLI image with Bash/coreutils and install
nothing (ADR 0003 and the CI/CD standard). Validate locally before pushing with
`python scripts/project.py check` or `bash scripts/validate.sh`; the pre-push hook is an
optional convenience. Hybrid local verification still includes Python application
checks. With `--ci github` a validation-only GitHub workflow is generated instead of the Bitbucket pipeline.

Validation receipt: the last stage of `python scripts/project.py check` writes
`.validation/deploy-receipt.sha256` (SHA-256 of the catalog, `deployment/environments.conf`
and every catalog template). `scripts/deploy.sh` refuses `preflight`, `plan`, `execute` and the
batch modes without a receipt that matches the current bytes, so a direct run cannot skip
validation; in Bitbucket the validation step passes the receipt to later steps as an artifact.
The receipt is a binding, not a signature: a hand-written receipt is a deliberate bypass.
`--auth-only` and `inspect` need no receipt. Execution additionally requires the change set to
contain exactly the validated catalog template.

The generated environment configuration is initially empty and the sample stack is
disabled, so an unconfigured branch deployment refuses to run. No AWS operation is
part of initialization, local tool bootstrap or local verification.

## Catalog and stack contracts

Each non-comment row has five whitespace-separated fields (legacy four-field rows
remain accepted, with trigger `auto`):

```text
03-storage artifact-storage stacks/storage/artifacts.yaml - auto
```

Fields: stage, unique stack identifier, unique relative `.yaml` or `.yml` template,
comma-separated enabled environments or `-` (disabled everywhere), and trigger
`auto` or `manual`. Stages use
`NN-domain`, ordered lexically; row order breaks ties. Multiple stacks per stage
are supported. List prerequisites before consumers, including within one stage.
No graph inference or reordering occurs. Duplicate entries, malformed rows,
traversal, symlinks, missing templates and inline bodies above 51,200 bytes fail.
Catalog entries are infrastructure-relative even in Hybrid.

Run `bash scripts/deploy.sh catalog` to check locally without AWS. `verify` runs
this check, shell syntax, fake-AWS engine regressions, cfn-lint, Guard and the
existing positive/negative fixtures. All templates under stacks are linted,
including disabled templates. Missing tools fail with installation guidance.
Use Bash 4+ (Git Bash on Windows); shell files and hooks use LF via `.gitattributes`.

For one selected stack, the optional runner resolves each parameter from:

1. `EnvironmentName` = explicitly selected environment.
2. A uniquely named output from an earlier catalog stack in the same account,
   region and namespace, which exists and is healthy.
3. The template's CloudFormation default (the parameter is omitted from the API input).

Batch runs (`deploy.sh` and `--manual`) first run a read-only preflight over **all**
selected stacks: target status, every required parameter and its provider (including
outputs declared by a stack created earlier in the same run). Any unresolvable input
stops the run before the first change set. This prevents known configuration failures;
it is not a multi-stack transaction, and an execution failure can still leave earlier
stacks updated. Missing required inputs and duplicate output keys fail before change-set creation.
Disabled upstream stacks can supply existing outputs but are never created or
updated implicitly. Missing upstream stacks are diagnosed and skipped; unhealthy
stacks and output access errors fail closed. AccessDenied is never stack absence.
`NoEcho` inputs cannot use Outputs. Never place secrets in Outputs or nonsensitive
parameters. The runner logs resource/key diagnostics, never parameter or output
values; temporary parameter/token files use restrictive permissions and are removed.
Do not enable shell tracing in credential-bearing jobs.

Use Ref/GetAtt/Sub and pseudo-parameters inside a template. Use parameter/output
names as stable inter-stack contracts. AWS-managed SSM parameter types receive
parameter *keys*, typically through template defaults; CloudFormation resolves
them. Supported Secrets Manager/SSM secure dynamic references remain in supported
resource properties and are resolved by CloudFormation, never by this runner.
No custom placeholders, secret retrieval or arbitrary cross-account imports.
Default inputs are applied afresh on UPDATE; existing values are not silently
preserved with UsePreviousValue. Review this in the change set.

## Optional deployment configuration

`deployment/environments.conf` ships with comments only. Every operation except
catalog checking refuses to run until configured. Each row has seven fields:

```text
sandbox sandbox SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE project
```

These are branch, environment, account variable name, explicit region, deployment
role variable name, execution role variable name and namespace. Configure your own
branch/account mapping (for example dev, cert, main); no environment fallback exists.
Each branch/environment must be unique. Version the mapping and catalog enablement;
keep account IDs and role ARN values in Bitbucket deployment variables. The existing
JSON environment contract serves the separate read-only inspection skill and should
be aligned explicitly when that optional workflow is used.

Required Bitbucket deployment variables: the three referenced account/role variables
and `AWS_REGION` (table and how to obtain them: the OIDC guide `OIDC_BITBUCKET.md`,
generated with `--ci bitbucket`). The script rejects inherited static credentials/profiles,
isolates AWS config files, uses a temporary web-identity token, checks STS account and
assumed role, and rejects branch/environment/region mismatches. Branch naming alone grants no
AWS permission.

The account OIDC provider is created by the operator. The CI deployment role,
CloudFormation execution role and workload permissions boundary are defined in
`stacks/bootstrap/deployment-identities.yaml`, outside the catalog (catalog rows under
`stacks/bootstrap/` are rejected), and change only through the operator script
`scripts/bootstrap.sh` (modes `check`, `status`, `provider`, `plan`, `apply`, `deploy`).
Commands, the role matrix and the security model are in [AWS_SETUP.md](AWS_SETUP.md);
errors are in [TROUBLESHOOTING.md](TROUBLESHOOTING.md); the guided path is
[START_HERE](../START_HERE.md).

Contracts that stay here: every mode runs cfn-lint, Guard (`security` + `bootstrap` rule sets)
and `scripts/template_checks.py` before any AWS write; apply repeats them and refuses a
change set whose template or parameters differ from the current ones, any removal,
replacement, import or nested change. The operator's account is verified with STS, and
`BOOTSTRAP_OIDC_PROVIDER_ARN`, `BOOTSTRAP_OIDC_AUDIENCE` and `BOOTSTRAP_OIDC_SUBJECT`
(repository + deployment environment, never a branch) are required. Termination protection is
enabled on the bootstrap stack. `REPLACE_WITH_WORKSPACE` in the template's OIDC condition keys
must be replaced first. The shipped execution role covers the storage domain and bounded
workload roles; extend it per domain with explicit actions (see the IAM standard).
A boundary is a ceiling, not a grant, and does not limit who can assume a role.
Offline tests cannot attest deployed trust, permissions, boundaries or account security.

## Review and authorization

The runner needs Bash/coreutils and AWS CLI v2, with no Python packages. The generated
Bitbucket file has a shallow clone, reusable step anchors, a validation step, OIDC deployment steps,
`dev` and `cert` branch examples, manual stack selection and OIDC-only custom pipelines.
Branch keys and deployment names are user configuration, not account authorization.

- `bash scripts/deploy.sh`: select enabled `auto` stacks in catalog order.
- `bash scripts/deploy.sh --manual id[,id...]`: select only the named enabled `manual`
  stacks. Unknown, duplicate, auto or disabled IDs fail before AWS calls.
- `bash scripts/deploy.sh --auth-only`: verify OIDC identity and stop, without any
  CloudFormation operation.

Both deployment aliases create plans and execute Add-only change sets. A Modify is
never implicitly approved: its plan is left for review and execution via the separate
exact-ARN command/custom pipeline below. Removals, replacements and nested changes
remain refused. Empty plans are skipped; failures stop later stacks. Nonselected and
disabled stacks are never modified; existing upstream outputs remain usable.

The default sample is disabled/auto. To use `deploy-dev-manual`, register appropriate
manual stacks and edit `MANUAL_STACKS` choices in the template. No compute-specific
resources or project identifiers are generated. `dev` validates, then deploys configured
auto additions; `cert` validates automatically, then waits for a manual deployment step.
Atlassian documents that the first step of a pipeline cannot be manual
(`scripts/pipeline_check.py` CI-01). The custom reviewed-execution steps
accept `CHANGE_SET_ARN` independently, after reviewing the actual change set.

`bitbucket-pipelines.yml.example` (in the deployment directory) is only a supplemental optional fragment
for explicit one-stack planning/review; merge it into the root file (it reuses its anchors).

After separate authorization to create a plan (an AWS mutation):

```bash
bash scripts/deploy.sh plan sandbox artifact-storage --authorize-plan
```

The runner creates one change set and leaves it unexecuted. Review the exact ARN,
resource/property effects, IAM/network/security changes and all Modify operations.
Set `CFN_REVIEWED_IAM=yes` only after authorizing IAM capabilities. Add is not a
security approval; Modify is not inherently safe. Remove, imports, replacement
True/Conditional/unknown, nested stacks and non-resource changes are refused.
Those changes need a separately authorized procedure outside this runner.
Empty change sets succeed without execution. Failed plans remain for manual cleanup.

After reviewing the immutable change set, authorize that exact ARN independently:

```bash
bash scripts/deploy.sh execute sandbox "$CHANGE_SET_ARN" --authorize-execution "$CHANGE_SET_ARN"
```

Execution repeats identity, enabled-catalog membership, availability and change-risk
checks. It also requires the stack's current RoleARN to match the configured
ExecutionRole; absent/different roles require separate operator investigation or
migration. DescribeChangeSet does not expose RoleARN; enforce the role at creation
through IAM as above and review CloudTrail when needed. No role migration is implicit.
Rollback remains enabled. CLI calls have connect/read timeouts; plan polling is
bounded at ten minutes and stack completion at one hour. Failures/rollbacks stop.
The execution status must complete as well as the stack. Do not rerun after a timeout
without inspecting the remote state. No sequence of stacks is transactional; inspect,
plan, review and execute prerequisites in catalog order before consumers. Downstream
stacks run only if enabled and selected by the chosen batch mode. CloudFormation's own rollback does not undo earlier stacks.

Use provider deployment permissions and independent approval steps for execution.
Pipeline selection and flags are not IAM security controls. Configure provider
deployment permissions and scoped role policies before enabling catalog entries.

## Official sources and CloudFormation validation

For current CloudFormation behavior, limits, resource properties, tool versions and security
recommendations, use the [official documentation standard](../agent/standards/official-documentation.md)
and cite the AWS User Guide, Template Reference or API reference that supports the decision.
Shape stack boundaries around lifecycle and ownership; use parameters with useful types and
constraints, pseudo-parameters for account/Region/stack context, and stable outputs for intentional
stack interfaces. Tag supported resources for owner, environment and cost allocation. Verify
property behavior and regional/resource support against the resource reference before relying on
it.

Review each resource's security and lifecycle choices: least privilege, encryption and public
access controls where the service supports them, logging, and explicit deletion/replacement
retention. Use Secrets Manager or Systems Manager dynamic references for secrets. `NoEcho` masks
some parameter displays but does not redact Metadata, Outputs, or values exposed through primary
resource identifiers; do not treat it as secret storage. Retained resources and snapshots can
continue to incur charges, so choose retention, backup and rollback behavior with the data owner,
recovery needs and cost in view. Avoid assuming that one retention or rollback setting suits every
resource or environment.

AWS's [CloudFormation best practices](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/best-practices.html)
cover stack lifecycle/ownership, parameter constraints, pseudo parameters, tagging, quotas,
rollback triggers and policy-as-code. Consult the resource-specific documentation for actual
property support and update behavior.

The existing local `verify` command runs cfn-lint and Guard against the repository's templates
and rules and reports installation guidance when either tool is missing. Keep using this existing
validation instead of adding a parallel check or new mandatory validator. AWS documents
[cfn-lint](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-lint.html) for
schema/rule checks and [Guard](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cloudformation-guard.html)
for policy-as-code. These checks are offline and do not prove live account state or deployment
success.

Before an authorized update, create and review the exact CloudFormation change set; review
resource/property effects, replacements and removals, IAM and network changes, and drift that
could be overwritten. A change set previews impact but does not guarantee update success. Check
drift when out-of-band changes may affect the operation, understanding that CloudFormation only
reports drift for supported properties explicitly present in the template or parameter values.
AWS documents [change sets](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-changesets.html),
[drift detection](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html),
and [best practices](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/best-practices.html).
Any account-aware operation still requires explicit authorization and appropriate credentials.

## Local hooks, inspection and independence

Optionally activate the local pre-push hook per clone:

```bash
chmod +x .githooks/pre-push
git config --local core.hooksPath .githooks
```

It runs local verification. No global config is modified; hooks are bypassable and
are not a substitute for CI. Use `PYTHON` to select a compatible Python interpreter.
For optional read-only AWS work, reuse `.agents/skills/aws-infrastructure-inspection`;
its expected read-only role and output allowlist are separate from deployment approval.
Canonical AGENTS.md, Claude views, work/route/receipts/checkpoint/resume, doctor and
detach remain the normal engineering workflow. Removing `.agentready/` keeps all
source, scripts, tests, policies, CI and instructions; no AgentReady runtime is needed.

Authoritative API contracts:
[CreateChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/create-change-set.html),
[DescribeChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/describe-change-set.html),
[ExecuteChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/execute-change-set.html),
[ValidateTemplate](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/validate-template.html),
[Bitbucket OIDC](https://support.atlassian.com/bitbucket-cloud/docs/deploy-on-aws-using-bitbucket-pipelines-openid-connect/).

## AWS CloudFormation source set

For CloudFormation work, start with the applicable AWS CloudFormation User Guide or Template
Reference page. The [AWS agent setup guide](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/agent-setup-guide.html)
documents optional AWS CloudFormation skill and AWS IaC MCP Server setup. A connected AWS
Knowledge MCP can search and read official AWS documentation; AWS IaC MCP offers CloudFormation
documentation search and local validation/compliance capabilities. These are optional aids,
not runtime or account prerequisites.

### Verified references (2026-10-21)

- [CloudFormation best practices](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/best-practices.html):
  AWS recommends practices including change sets, regular drift detection, least privilege, and
  policy-as-code with Guard.
- [Validate templates with cfn-lint](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-lint.html):
  local schema and rule checks; AWS also documents validation-scope limitations.
- [Validate templates with Guard](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cloudformation-guard.html):
  policy-as-code checks for JSON/YAML including CloudFormation templates and change sets.
- [Update stacks using change sets](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-changesets.html):
  preview proposed resource changes before execution; a change set does not guarantee update success.
- [Detect unmanaged changes with drift detection](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html):
  drift detection compares supported, explicitly configured properties with live resource state.
- [AWS agent setup guide](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/agent-setup-guide.html):
  documents AWS IaC MCP Server features and agent setup. Review setup and permissions before
  enabling any account-capable tools.

- [CloudFormation Parameters syntax](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/parameters-section-structure.html):
  input constraints and the limits of `NoEcho`; it does not redact Metadata, Outputs, or values
  exposed through primary resource identifiers.
- [CloudFormation security best practices](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/security-best-practices.html):
  least-privilege access, external secret references, and CloudTrail logging guidance.
- [DeletionPolicy](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-attribute-deletionpolicy.html)
  and [UpdateReplacePolicy](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-attribute-updatereplacepolicy.html):
  deletion and replacement retention behavior, including continuing charges for retained resources.
- [CloudFormation Validate](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cloudformation-validate.html):
  optional local validation with built-in and custom rules. This repository's existing
  infrastructure verification uses cfn-lint and Guard; adding a parallel validator requires a
  separate, explicit decision.
- [CloudFormation pseudo parameters](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/pseudo-parameter-reference.html):
  avoid hardcoded account, Region, and stack context.
