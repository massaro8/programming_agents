#!/usr/bin/env bash
# Exercise a disposable copy only. AWS is always replaced by the bundled simulator.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
[[ ! -d "$repo/infrastructure" ]] || repo="$repo/infrastructure"
# Hybrid puts tests under infrastructure but scripts remain at repository root.
scripts="$repo/scripts"
[[ -d $scripts ]] || scripts="$repo/../scripts"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/project/scripts" "$work/project/stacks/storage" "$work/project/deployment" "$work/bin"
cp "$scripts/cfn_lib.sh" "$scripts/deploy.sh" "$work/project/scripts/"
cp "$repo/tests/engine/aws-fake.sh" "$work/bin/aws"
chmod +x "$work/bin/aws"
export PATH="$work/bin:$PATH" MOCK_LOG="$work/aws.log"
export BITBUCKET_BRANCH=sandbox BITBUCKET_DEPLOYMENT_ENVIRONMENT=sandbox AWS_REGION=eu-west-1
export BITBUCKET_STEP_OIDC_TOKEN=synthetic-offline-token
export SANDBOX_ACCOUNT=123456789012 SANDBOX_DEPLOYMENT_ROLE=arn:aws:iam::123456789012:role/deploy SANDBOX_EXECUTION_ROLE=arn:aws:iam::123456789012:role/execute
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE AWS_DEFAULT_PROFILE AWS_SECURITY_TOKEN AWS_WEB_IDENTITY_TOKEN_FILE AWS_DEFAULT_REGION
cd "$work/project"
printf '%s\n' 'sandbox sandbox SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE project' >deployment/environments.conf
printf '%s\n' 'Resources: {}' >stacks/storage/example.yaml
catalog() { printf '%s\n' '03-storage artifact-storage stacks/storage/example.yaml sandbox' >stacks/catalog.conf; }
# Stand-in for the receipt that `project.py check` writes after a successful validation (same format).
receipt() {
  local templates
  mkdir -p .validation
  mapfile -t templates < <(find stacks -type f \( -name '*.yaml' -o -name '*.yml' \) | sort)
  sha256sum stacks/catalog.conf deployment/environments.conf "${templates[@]}" >.validation/deploy-receipt.sha256
}
pass() { [[ -n ${KEEP_RECEIPT:-} ]] || receipt; bash scripts/deploy.sh "$@" >"$work/result" 2>&1 || { cat "$work/result"; exit 1; }; }
fail() { [[ -n ${KEEP_RECEIPT:-} ]] || receipt; if bash scripts/deploy.sh "$@" >"$work/result" 2>&1; then echo "Unexpected success: $*"; exit 1; fi; }
expect() { grep -q "$1" "$work/result" || { cat "$work/result"; exit 1; }; }
arn=arn:aws:cloudformation:eu-west-1:123456789012:changeSet/review/unique
catalog
pass catalog
fail
expect 'Modify requires explicit change-set review'
cp deployment/environments.conf "$work/config"
printf '# unconfigured\n' >deployment/environments.conf
fail inspect sandbox
expect unconfigured
cp "$work/config" deployment/environments.conf
pass inspect sandbox
BITBUCKET_BRANCH=unknown fail inspect sandbox
expect mismatch
AWS_REGION=us-east-1 fail inspect sandbox
expect mismatch
MOCK_ACCOUNT=999999999999 fail inspect sandbox
expect identity
MOCK_IDENTITY=arn:aws:sts::123456789012:assumed-role/wrong/session fail inspect sandbox
expect identity
AWS_ACCESS_KEY_ID=static fail inspect sandbox
expect forbidden
fail plan sandbox artifact-storage
expect authorize-plan
pass plan sandbox artifact-storage --authorize-plan
expect 'Plan only'
! grep -q execute-change-set "$MOCK_LOG" || { echo 'Plan-only run executed a change set'; exit 1; }
MOCK_PARAMETERS=$'Required\tNone\tFalse' fail plan sandbox artifact-storage --authorize-plan
expect 'Missing required input'
MOCK_PARAMETERS=$'SsmKey\t/path/to/parameter\tFalse' pass plan sandbox artifact-storage --authorize-plan
MOCK_CHANGES=$'Remove\tBucket\tAWS::S3::Bucket\tNone' fail plan sandbox artifact-storage --authorize-plan
expect 'Deletion/import'
MOCK_CHANGES=$'Modify\tBucket\tAWS::S3::Bucket\tConditional' fail plan sandbox artifact-storage --authorize-plan
expect 'Replacement risk'
MOCK_UNSUPPORTED=1 fail plan sandbox artifact-storage --authorize-plan
expect Nested
MOCK_CHANGE_STATUS=FAILED MOCK_EMPTY=True pass plan sandbox artifact-storage --authorize-plan
expect 'Empty change set'
MOCK_CHANGE_STATUS=FAILED fail plan sandbox artifact-storage --authorize-plan
expect failed
fail execute sandbox "$arn" --authorize-execution different
MOCK_EXECUTION_ROLE=arn:aws:iam::123456789012:role/wrong fail execute sandbox "$arn" --authorize-execution "$arn"
expect ExecutionRole
# Synthetic unsigned JWTs (the simulator never validates them): exp in the past / far future.
jwt() { printf 'eyJhbGciOiJub25lIn0.%s.c2ln' "$(printf '{"sub":"x","exp":%s}' "$1" | base64 | tr -d '=
' | tr '/+' '_-')"; }
executions=$(grep -c 'execute-change-set' "$MOCK_LOG" || true)
BITBUCKET_STEP_OIDC_TOKEN=$(jwt 1000) fail execute sandbox "$arn" --authorize-execution "$arn"
expect 'OIDC token expires in'
[[ $(grep -c 'execute-change-set' "$MOCK_LOG" || true) == "$executions" ]] || { echo 'Expired token reached execute-change-set'; exit 1; }
BITBUCKET_STEP_OIDC_TOKEN=$(jwt 4102444800) pass --auth-only
expect 'token lifetime left: [0-9]* s'
! grep -q 'eyJ' "$work/result" || { echo 'Token content logged'; exit 1; }
pass execute sandbox "$arn" --authorize-execution "$arn"
MOCK_EXECUTION_FAILURE=1 fail execute sandbox "$arn" --authorize-execution "$arn"
expect 'execution failed'
MOCK_STATUS=UPDATE_ROLLBACK_COMPLETE fail execute sandbox "$arn" --authorize-execution "$arn"
expect 'failed or rolled back'
printf '%s\n' '03-storage artifact-storage stacks/storage/example.yaml -' >stacks/catalog.conf
fail plan sandbox artifact-storage --authorize-plan
expect disabled
# Two earlier disabled stacks may supply outputs, but ambiguous names must fail.
printf '%s\n' 'Resources: {}' >stacks/storage/upstream.yml
printf '%s\n' 'Resources: {}' >stacks/storage/another.yml
printf '%s\n' '01-network network stacks/storage/upstream.yml -' '03-storage artifact-storage stacks/storage/example.yaml sandbox' >stacks/catalog.conf
MOCK_PARAMETERS=$'NetworkId\tNone\tFalse' pass plan sandbox artifact-storage --authorize-plan
MOCK_PARAMETERS=$'NetworkId\tNone\tTrue' fail plan sandbox artifact-storage --authorize-plan
expect Secret
MOCK_MISSING=1 MOCK_PARAMETERS=$'NetworkId\tNone\tFalse' fail plan sandbox artifact-storage --authorize-plan
expect 'Missing required input'
MOCK_STATUS=UPDATE_FAILED fail plan sandbox artifact-storage --authorize-plan
expect unhealthy
MOCK_DENIED=1 fail plan sandbox artifact-storage --authorize-plan
expect 'not treated as absence'
printf '%s\n' '02-network other stacks/storage/another.yml -' >>stacks/catalog.conf
fail catalog
expect order
printf '%s\n' '01-network network stacks/storage/upstream.yml -' '02-network other stacks/storage/another.yml -' '03-storage artifact-storage stacks/storage/example.yaml sandbox' >stacks/catalog.conf
fail plan sandbox artifact-storage --authorize-plan
expect Ambiguous
# Catalog diagnostics, same-stage ordering, and malformed paths.
catalog
printf '%s\n' '03-storage other stacks/storage/another.yml sandbox' >>stacks/catalog.conf
pass catalog
printf '%s\n' '03-storage other stacks/storage/upstream.yml sandbox' >>stacks/catalog.conf
fail catalog
expect Duplicate
printf '%s\n' '03-storage sample stacks/../outside.yaml sandbox' >stacks/catalog.conf
fail catalog
expect Unsafe
printf '%s\n' '03-storage sample stacks/storage/missing.yml sandbox' >stacks/catalog.conf
fail catalog
expect Missing
printf '%s\n' '03-storage sample stacks/storage/example.yaml sandbox auto extra' >stacks/catalog.conf
fail catalog
expect 'four fields'
catalog
# Pipeline aliases use OIDC only, select by trigger, and never auto-execute Modify.
: >"$MOCK_LOG"
pass --auth-only
! grep -q cloudformation "$MOCK_LOG" || { echo '--auth-only called CloudFormation'; exit 1; }
expect 'nothing deployed'
: >"$MOCK_LOG"
MOCK_CHANGES=$'Add\tArtifacts\tAWS::S3::Bucket\tNone' pass
[[ $(grep -c execute-change-set "$MOCK_LOG") == 1 ]]
MOCK_CHANGES=$'Modify\tArtifacts\tAWS::S3::Bucket\tFalse' fail
expect 'Modify requires explicit change-set review'
# The sample becomes manual only after explicit catalog configuration.
printf '%s\n' '03-storage artifact-storage stacks/storage/example.yaml sandbox manual' >stacks/catalog.conf
: >"$MOCK_LOG"
pass
! grep -q create-change-set "$MOCK_LOG" || { echo 'Manual stack created a change set on push'; exit 1; }
MOCK_CHANGES=$'Add\tArtifacts\tAWS::S3::Bucket\tNone' pass --manual artifact-storage
fail --manual artifact-storage,artifact-storage
expect Duplicate
fail --manual unknown
expect Unknown
catalog
fail --manual artifact-storage
expect 'not manual'
printf '%s\n' '03-storage artifact-storage stacks/storage/example.yaml - manual' >stacks/catalog.conf
fail --manual artifact-storage
expect disabled
printf '%s\n' '03-storage artifact-storage stacks/storage/example.yaml sandbox invalid' >stacks/catalog.conf
fail catalog
expect 'Invalid catalog trigger'
catalog
# RT-ENG-01: recorded describe-change-set responses through the real inspect_change_set queries.
# plan inspects in reviewed mode; execute-additions inspects in add-only mode. Only the listed cases may pass.
export MOCK_QUERY_HELPER="$repo/tests/engine/changeset_query.py"
fixtures="$repo/tests/engine/changesets"
catalog
for name in add-only modify-replacement-false mixed-add-modify-false modify-replacement-true modify-replacement-conditional modify-replacement-absent remove import dynamic sync-with-actual nested-stack-modify non-resource-change last-change-is-remove; do
  [[ -f $fixtures/$name.json ]] || { echo "Missing change-set fixture: $name"; exit 1; }
  case $name in add-only|modify-replacement-false|mixed-add-modify-false) reviewed=pass ;; *) reviewed=fail ;; esac
  case $name in add-only) additions=pass ;; *) additions=fail ;; esac
  if [[ $reviewed == pass ]]; then
    MOCK_CHANGESET_JSON="$fixtures/$name.json" pass plan sandbox artifact-storage --authorize-plan
  else
    MOCK_CHANGESET_JSON="$fixtures/$name.json" fail plan sandbox artifact-storage --authorize-plan
  fi
  : >"$MOCK_LOG"
  if [[ $additions == pass ]]; then
    MOCK_CHANGESET_JSON="$fixtures/$name.json" pass execute-additions sandbox "$arn" --authorize-execution "$arn"
    grep -q execute-change-set "$MOCK_LOG" || { echo "add-only change set was not executed: $name"; exit 1; }
  else
    MOCK_CHANGESET_JSON="$fixtures/$name.json" fail execute-additions sandbox "$arn" --authorize-execution "$arn"
    ! grep -q execute-change-set "$MOCK_LOG" || { echo "Gate bypassed in add-only mode: $name"; exit 1; }
  fi
done
MOCK_CHANGESET_JSON="$fixtures/modify-replacement-false.json" fail execute-additions sandbox "$arn" --authorize-execution "$arn"
expect 'Modify requires explicit change-set review'
MOCK_CHANGESET_JSON="$fixtures/modify-replacement-true.json" fail plan sandbox artifact-storage --authorize-plan
expect 'Replacement risk'
MOCK_CHANGESET_JSON="$fixtures/last-change-is-remove.json" fail plan sandbox artifact-storage --authorize-plan
expect 'Deletion/import'
MOCK_CHANGESET_JSON="$fixtures/nested-stack-modify.json" fail plan sandbox artifact-storage --authorize-plan
expect 'Nested'
MOCK_CHANGESET_JSON="$fixtures/non-resource-change.json" fail plan sandbox artifact-storage --authorize-plan
expect 'non-resource'
# An engine query the simulator does not know must fail closed (exit 99), never pass silently.
printf '%s\n' '{"Changes": []}' >"$work/empty-changes.json"
MOCK_CHANGESET_JSON="$work/empty-changes.json" fail plan sandbox artifact-storage --authorize-plan
expect 'Empty change set'
MOCK_CHANGESET_JSON="$fixtures/add-only.json" bash -c "'$work/bin/aws' cloudformation describe-change-set --change-set-name x --query 'Changes[].Type' --output text" >/dev/null 2>&1 && { echo 'Fake accepted an unknown change-set query'; exit 1; }
# RT-ENG-04: global preflight. No change set may exist when a later selected stack cannot be configured.
printf '%s\n' 'Resources: {}' >stacks/storage/first.yml
printf '%s\n' 'Resources: {}' >stacks/storage/second.yml
printf '%s\n' '01-base first stacks/storage/first.yml sandbox' '02-app second stacks/storage/second.yml sandbox' >stacks/catalog.conf
printf 'MissingInput\tNone\tFalse\n' >stacks/storage/second.yml.params
: >"$MOCK_LOG"
MOCK_MISSING=1 fail
expect 'second'
expect 'MissingInput'
! grep -q create-change-set "$MOCK_LOG" || { echo 'Change set created despite failed preflight'; exit 1; }
# Positive: an output declared by the first selected stack (not yet existing) provides the parameter.
printf '%s\n' 'Resources: {}' 'Outputs:' '  MissingInput:' '    Value: example' '  Other:' '    Value: x' 'Metadata:' '  NotAnOutput:' '    Value: x' >stacks/storage/first.yml
: >"$MOCK_LOG"
MOCK_MISSING=1 pass preflight sandbox first,second
expect 'Preflight passed'
! grep -q create-change-set "$MOCK_LOG" || { echo 'Read-only preflight created a change set'; exit 1; }
# A key outside the Outputs block, or a nested key, must not count as a provider (fail-closed static scan).
printf '%s\n' 'Resources: {}' 'Metadata:' '  MissingInput:' '    Value: x' >stacks/storage/first.yml
MOCK_MISSING=1 fail preflight sandbox first,second
expect 'MissingInput'
printf '%s\n' 'Resources: {}' 'Outputs:' '    MissingInput:' '      Value: x' >stacks/storage/first.yml
MOCK_MISSING=1 fail preflight sandbox first,second
# NoEcho parameters must not be provided by outputs.
printf '%s\n' 'Resources: {}' 'Outputs:' '  MissingInput:' '    Value: x' >stacks/storage/first.yml
printf 'MissingInput\tNone\tTrue\n' >stacks/storage/second.yml.params
MOCK_MISSING=1 fail preflight sandbox first,second
expect 'secret parameter MissingInput'
printf 'MissingInput\tNone\tFalse\n' >stacks/storage/second.yml.params
# Selecting only the second stack: the first is neither existing nor selected, so nothing provides the input.
MOCK_MISSING=1 fail preflight sandbox second
expect 'MissingInput'
# Unhealthy target and unknown/disabled selections are refused.
MOCK_STATUS=UPDATE_FAILED fail preflight sandbox first,second
expect unhealthy
fail preflight sandbox first,nothing
expect Unknown
# A default or an existing healthy upstream output also satisfies the parameter (existing behaviour kept).
printf 'MissingInput\tdefault\tFalse\n' >stacks/storage/second.yml.params
MOCK_MISSING=1 pass preflight sandbox first,second
printf 'NetworkId\tNone\tFalse\n' >stacks/storage/second.yml.params
pass preflight sandbox second
# RT-ENG-03: access errors during preflight stop the run before any change set.
: >"$MOCK_LOG"
MOCK_DENIED=1 fail
expect 'not treated as absence'
! grep -q create-change-set "$MOCK_LOG" || { echo 'Change set created after preflight AccessDenied'; exit 1; }
# Full run with a satisfiable configuration preflights first, then plans in catalog order.
printf 'MissingInput\tdefault\tFalse\n' >stacks/storage/second.yml.params
: >"$MOCK_LOG"
MOCK_CHANGES=$'Add\tArtifacts\tAWS::S3::Bucket\tNone' pass
[[ $(grep -c create-change-set "$MOCK_LOG") == 2 ]]
rm -f stacks/storage/second.yml.params
# Bootstrap IAM templates are never catalog stacks.
mkdir -p stacks/bootstrap
printf '%s\n' 'Resources: {}' >stacks/bootstrap/roles.yaml
printf '%s\n' '00-bootstrap roles stacks/bootstrap/roles.yaml sandbox' >stacks/catalog.conf
fail catalog
expect 'only by scripts/bootstrap.sh'
printf '%s\n' '00-bootstrap roles stacks/Bootstrap/roles.yaml sandbox' >stacks/catalog.conf
fail catalog
catalog
# RT-ENG-05: direct runs cannot skip validation. No receipt, a stale receipt or an incomplete receipt stops
# plan/execute/preflight and the pipeline aliases before any AWS call; read-only identity checks stay available.
: >"$MOCK_LOG"
rm -rf .validation
KEEP_RECEIPT=1 fail plan sandbox artifact-storage --authorize-plan
expect 'Missing validation receipt'
KEEP_RECEIPT=1 fail
expect 'Missing validation receipt'
KEEP_RECEIPT=1 fail execute sandbox "$arn" --authorize-execution "$arn"
expect 'Missing validation receipt'
KEEP_RECEIPT=1 fail preflight sandbox artifact-storage
expect 'Missing validation receipt'
[[ ! -s $MOCK_LOG ]] || { echo 'AWS was called without a validation receipt'; exit 1; }
KEEP_RECEIPT=1 pass --auth-only
receipt
printf '%s\n' 'Resources: {}' '# changed after validation' >stacks/storage/example.yaml
: >"$MOCK_LOG"
KEEP_RECEIPT=1 fail plan sandbox artifact-storage --authorize-plan
expect 'changed after validation'
[[ ! -s $MOCK_LOG ]] || { echo 'AWS was called with a stale receipt'; exit 1; }
printf '%s\n' 'Resources: {}' >stacks/storage/example.yaml
receipt
grep -v 'example.yaml' .validation/deploy-receipt.sha256 >"$work/partial"; cp "$work/partial" .validation/deploy-receipt.sha256
KEEP_RECEIPT=1 fail plan sandbox artifact-storage --authorize-plan
expect 'does not cover stacks/storage/example.yaml'
receipt; printf 'not-a-hash  stacks/catalog.conf\n' >>.validation/deploy-receipt.sha256
KEEP_RECEIPT=1 fail plan sandbox artifact-storage --authorize-plan
expect 'Malformed validation receipt'
# The change set to execute must contain the validated template, not just target a catalog stack.
rm -f "$MOCK_LOG.template" "$MOCK_LOG.stack"
: >"$MOCK_LOG"
MOCK_PLANNED_TEMPLATE='Resources: {Injected: {Type: AWS::IAM::Role}}' fail execute sandbox "$arn" --authorize-execution "$arn"
expect 'differs from the validated catalog template'
! grep -q execute-change-set "$MOCK_LOG" || { echo 'Executed a change set with an unvalidated template'; exit 1; }
# Identity, key and permission additions are never auto-executed (bucket policies still are).
MOCK_CHANGES=$'Add\tRole\tAWS::IAM::Role\tNone' fail execute-additions sandbox "$arn" --authorize-execution "$arn"
expect 'requires explicit change-set review'
MOCK_CHANGES=$'Add\tKey\tAWS::KMS::Key\tNone' fail execute-additions sandbox "$arn" --authorize-execution "$arn"
expect 'requires explicit change-set review'
MOCK_CHANGES=$'Add\tRole\tAWS::IAM::Role\tNone' pass execute sandbox "$arn" --authorize-execution "$arn"
# Environments whose stack prefixes overlap would share IAM resource patterns.
cp deployment/environments.conf "$work/config"
printf '%s\n' 'sandbox-eu sandbox-eu SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE project' >>deployment/environments.conf
fail inspect sandbox
expect 'overlapping stack prefixes'
cp "$work/config" deployment/environments.conf
# The engine refuses the stack name reserved for the bootstrap.
printf '%s\n' '03-storage bootstrap stacks/storage/example.yaml sandbox' >stacks/catalog.conf
fail catalog
expect 'reserved'
printf '%s\n' '03-storage app-bootstrap stacks/storage/example.yaml sandbox' >stacks/catalog.conf
fail catalog
expect 'reserved'
catalog
# Hybrid layout: scripts at the repository root, deployment inputs under infrastructure/, and the root
# receipt names infrastructure/-prefixed paths (as `project.py check` writes it there).
hybrid="$work/hybrid"
mkdir -p "$hybrid/scripts" "$hybrid/infrastructure"
cp scripts/cfn_lib.sh scripts/deploy.sh "$hybrid/scripts/"
cp -r stacks deployment "$hybrid/infrastructure/"
hybrid_receipt() { # path prefix written into the root receipt: infrastructure/ (correct) or '' (wrong)
  mkdir -p "$hybrid/.validation"
  (
    cd "$hybrid/infrastructure"
    mapfile -t templates < <(find stacks -type f \( -name '*.yaml' -o -name '*.yml' \) | sort)
    sha256sum stacks/catalog.conf deployment/environments.conf "${templates[@]}"
  ) | sed "s#^\([0-9a-f]*\) \([ *]\)#\1 \2$1#" >"$hybrid/.validation/deploy-receipt.sha256"
}
hybrid_run() { if bash "$hybrid/scripts/deploy.sh" "$@" >"$work/result" 2>&1; then return 0; else return 1; fi; }
hybrid_receipt infrastructure/
hybrid_run plan sandbox artifact-storage --authorize-plan || { cat "$work/result"; echo 'Hybrid receipt refused'; exit 1; }
expect 'Plan only'
# A receipt inside infrastructure/ is not the root receipt.
rm -rf "$hybrid/.validation"
mkdir -p "$hybrid/infrastructure/.validation"
(cd "$hybrid/infrastructure" && sha256sum stacks/catalog.conf deployment/environments.conf stacks/storage/example.yaml >.validation/deploy-receipt.sha256)
! hybrid_run plan sandbox artifact-storage --authorize-plan || { echo 'Hybrid accepted a receipt under infrastructure/'; exit 1; }
expect 'Missing validation receipt'
rm -rf "$hybrid/infrastructure/.validation"
hybrid_receipt ''
! hybrid_run plan sandbox artifact-storage --authorize-plan || { echo 'Hybrid accepted unprefixed receipt paths'; exit 1; }
expect 'does not cover infrastructure/'
hybrid_receipt infrastructure/
printf '%s\n' '# changed after validation' >>"$hybrid/infrastructure/stacks/storage/example.yaml"
! hybrid_run plan sandbox artifact-storage --authorize-plan || { echo 'Hybrid accepted a changed template'; exit 1; }
expect 'receipt mismatch'
printf '%s\n' 'Engine offline regression tests passed'
