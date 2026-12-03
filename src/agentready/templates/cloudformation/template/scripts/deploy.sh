#!/usr/bin/env bash
# CI deployment entry point (runs after the validation step). Never called by local bootstrap/check/verify.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$repo"
source scripts/cfn_lib.sh
[[ ! -d infrastructure ]] || cd infrastructure
load_catalog

# Direct runs cannot skip validation: planning and executing require the receipt that the last stage of
# `python scripts/project.py check` writes after cfn-lint, Guard, template checks, fixtures and engine tests
# passed, and every deployment input must still have the validated bytes. There is no override variable;
# a hand-written receipt is a deliberate bypass (see docs/infrastructure/ENGINEERING.md).
verify_receipt() {
  local receipt="$repo/.validation/deploy-receipt.sha256" line path prefix=''
  [[ $PWD == "$repo" ]] || prefix='infrastructure/'
  [[ -f $receipt && ! -L $receipt ]] || die 'Missing validation receipt: run python scripts/project.py check first (in CI the validation step passes it as an artifact); nothing was sent to AWS'
  declare -A listed=()
  while IFS= read -r line || [[ -n $line ]]; do
    # Two spaces (text mode) or space-asterisk (binary mode, as some sha256sum builds write).
    [[ $line =~ ^[0-9a-f]{64}\ [\ *]([A-Za-z0-9_./-]+)$ ]] || die 'Malformed validation receipt'
    path=${BASH_REMATCH[1]}
    [[ $path != /* && $path != *..* ]] || die 'Unsafe validation receipt path'
    listed[$path]=1
  done <"$receipt"
  for path in stacks/catalog.conf deployment/environments.conf "${cat_template[@]}"; do
    [[ -n ${listed[$prefix$path]+x} ]] || die "Validation receipt does not cover $prefix$path; validate again"
  done
  (cd -- "$repo" && sha256sum --check --strict --quiet -- "$receipt" >/dev/null 2>&1) || die 'Deployment inputs changed after validation (receipt mismatch); validate again; nothing was sent to AWS'
}
# Pipeline aliases select only versioned enabled stacks; selection errors precede AWS calls.
if (($# == 0)) || [[ ${1:-} == --manual ]]; then
  batch_mode=auto
  requested=()
  if (($#)); then
    (($# == 2)) && [[ -n $2 ]] || die 'Usage: deploy.sh --manual <id>[,<id>...]'
    batch_mode=manual
    [[ $2 =~ ^[a-z][a-z0-9-]*(,[a-z][a-z0-9-]*)*$ ]] || die 'Invalid manual stack list'
    IFS=, read -r -a requested <<<"$2"
  fi
  environment=${BITBUCKET_DEPLOYMENT_ENVIRONMENT:-}
  [[ $environment =~ ^[a-z][a-z0-9-]*$ ]] || die 'Deployment disabled by default: explicit deployment environment required'
  verify_receipt
  declare -A selected=()
  if [[ $batch_mode == manual ]]; then
    for sid in "${requested[@]}"; do
      [[ -z ${selected[$sid]+x} ]] || die "Duplicate manual stack: $sid"
      found=0
      for i in "${!cat_id[@]}"; do
        if [[ ${cat_id[i]} == "$sid" ]]; then
          [[ ${cat_trigger[i]} == manual ]] || die "Stack $sid is not manual"
          [[ ,${cat_envs[i]}, == *",$environment,"* ]] || die "Stack $sid is disabled"
          found=1
        fi
      done
      ((found)) || die "Unknown manual stack: $sid"
      selected[$sid]=1
    done
  fi
  driver="$repo/scripts/deploy.sh"
  bash "$driver" --auth-only
  # Ordered selection (catalog order). A global read-only preflight runs before ANY change set so a
  # configuration that is already known to be unresolvable never leaves earlier stacks changed.
  run_ids=()
  for i in "${!cat_id[@]}"; do
    sid=${cat_id[i]}
    if [[ $batch_mode == manual ]]; then
      [[ -n ${selected[$sid]+x} ]] || continue
    else
      [[ ${cat_trigger[i]} == auto && ,${cat_envs[i]}, == *",$environment,"* ]] || continue
    fi
    run_ids+=("$sid")
  done
  ((${#run_ids[@]})) || exit 0
  preflight_list=$(IFS=,; printf '%s' "${run_ids[*]}")
  bash "$driver" preflight "$environment" "$preflight_list" || exit 1
  for sid in "${run_ids[@]}"; do
    arn=$(bash "$driver" plan "$environment" "$sid" --authorize-plan) || exit 1
    [[ -n $arn ]] || continue  # Empty change set.
    bash "$driver" execute-additions "$environment" "$arn" --authorize-execution "$arn" || exit 1
  done
  exit 0
fi
if [[ ${1:-} == --auth-only ]]; then
  (($# == 1)) || die 'Usage: deploy.sh --auth-only'
  set -- auth "${BITBUCKET_DEPLOYMENT_ENVIRONMENT:-}"
fi
mode=${1:-} environment=${2:-}
if [[ $mode == catalog && $# == 1 ]]; then log 'Catalog valid'; exit 0; fi
case $mode in
  preflight) (($# == 3)) && [[ -n $3 && $3 =~ ^[a-z][a-z0-9-]*(,[a-z][a-z0-9-]*)*$ ]] || die 'Usage: deploy.sh preflight <environment> <stack-id>[,<stack-id>...]' ;;
  auth|inspect) (($# == 2)) || die 'Usage: deploy.sh inspect <environment>' ;;
  plan) (($# == 4)) && [[ $4 == --authorize-plan ]] || die 'Usage: deploy.sh plan <environment> <stack-id> --authorize-plan (AWS write)' ;;
  execute|execute-additions) (($# == 5)) && [[ $4 == --authorize-execution && $5 == "$3" ]] || die 'Usage: deploy.sh execute <environment> <change-set-arn> --authorize-execution <same-arn>' ;;
  -h|--help|help)
    printf '%s\n' 'Usage (CI deployment engine; pipelines call it, operators rarely do):' \
      '  bash scripts/deploy.sh catalog                 offline catalog validation' \
      '  bash scripts/deploy.sh                         pipeline alias: validate, plan, execute add-only' \
      '  bash scripts/deploy.sh --manual <ids>          pipeline alias for manual stacks' \
      '  bash scripts/deploy.sh --auth-only             OIDC login test (test-<env>-oidc)' \
      '  bash scripts/deploy.sh inspect|preflight|plan|execute <env> ...   see docs/infrastructure/ENGINEERING.md' \
      'Every AWS mode needs the Bitbucket OIDC step environment; see docs/START_HERE.md.'
    exit 0 ;;
  *) die 'Deployment disabled by default. Commands: catalog, inspect, preflight, plan, execute; see ENGINEERING.md' ;;
esac
[[ $environment =~ ^[a-z][a-z0-9-]*$ ]] || die 'Explicit environment required'
[[ $mode == auth || $mode == inspect ]] || verify_receipt
safe_file deployment/environments.conf
# branch environment account-variable region role-variable execution-role-variable namespace
found=0
declare -A branches=() env_names=()
prefixes=()
while IFS= read -r line || [[ -n $line ]]; do
  line=${line%$'\r'}
  [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
  read -r branch env account_ref region role_ref execution_ref prefix extra <<<"$line"
  [[ -n $prefix && -z $extra ]] || die 'Deployment configuration requires seven columns'
  [[ $branch =~ ^[A-Za-z0-9][A-Za-z0-9/_.-]*$ && $env =~ ^[a-z][a-z0-9-]*$ && $prefix =~ ^[a-z][a-z0-9-]*$ && ${#prefix} -le 24 ]] || die 'Invalid branch/environment/namespace'
  [[ -z ${branches[$branch]+x} && -z ${env_names[$env]+x} ]] || die 'Duplicate branch/environment configuration'
  branches[$branch]=1 env_names[$env]=1
  prefixes+=("$prefix-$env-")
  for ref in "$account_ref" "$role_ref" "$execution_ref"; do
    [[ $ref =~ ^[A-Z][A-Z0-9_]*$ ]] || die 'Invalid deployment variable reference'
  done
  [[ $region =~ ^[a-z]{2}(-[a-z]+)+-[0-9]+$ ]] || die 'Invalid configured region'
  if [[ $env == "$environment" ]]; then
    expected_branch=$branch expected_region=$region namespace=$prefix
    account=${!account_ref:-} role=${!role_ref:-} execution_role=${!execution_ref:-}
    found=1
  fi
done <deployment/environments.conf
# IAM and stack patterns are <namespace>-<environment>-*: one environment's prefix must never cover another's.
for a in "${prefixes[@]}"; do
  for b in "${prefixes[@]}"; do
    [[ $a == "$b" || $b != "$a"* ]] || die "Environments with overlapping stack prefixes: ${a%-} and ${b%-} (rename one)"
  done
done
((found)) || die 'Deployment workflow is unconfigured for this environment'
for envs in "${cat_envs[@]}"; do
  [[ $envs != - ]] || continue
  IFS=, read -r -a names <<<"$envs"
  for e in "${names[@]}"; do [[ -n ${env_names[$e]+x} ]] || die "Unknown catalog environment: $e"; done
done
[[ ${BITBUCKET_BRANCH:-} == "$expected_branch" && ${BITBUCKET_DEPLOYMENT_ENVIRONMENT:-} == "$environment" ]] || die 'Branch/deployment environment mismatch'
[[ ${AWS_REGION:-} == "$expected_region" && ${AWS_DEFAULT_REGION:-$expected_region} == "$expected_region" ]] || die 'Region mismatch or missing AWS_REGION'
[[ $account =~ ^[0-9]{12}$ ]] || die 'Missing expected account reference'
[[ $role =~ ^arn:(aws|aws-us-gov|aws-cn):iam::$account:role/[A-Za-z0-9/+=,.@_-]+$ ]] || die 'Missing/invalid DeploymentRole ARN'
partition=${BASH_REMATCH[1]}
[[ $execution_role =~ ^arn:$partition:iam::$account:role/[A-Za-z0-9/+=,.@_-]+$ && $execution_role != "$role" ]] || die 'Separate same-account ExecutionRole required'
for key in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE AWS_DEFAULT_PROFILE AWS_SECURITY_TOKEN AWS_WEB_IDENTITY_TOKEN_FILE; do
  [[ -z ${!key:-} ]] || die "Inherited credential source forbidden: $key"
done
[[ -n ${BITBUCKET_STEP_OIDC_TOKEN:-} ]] || die 'Missing Bitbucket OIDC token; configure oidc: true and deployment'
command -v aws >/dev/null || die 'Missing AWS CLI v2'
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
umask 077
printf '%s' "$BITBUCKET_STEP_OIDC_TOKEN" >"$work/token"
# Seconds until the step token expires (exp claim of its JWT payload); empty when unreadable.
# AWS credentials come from AssumeRoleWithWebIdentity with this token. The CLI may reuse a cached
# STS session, but every new session needs a still-valid token, so the token bounds the step once
# the cached session ends. Only this number is ever logged, never the token.
token_remaining() {
  local payload exp
  payload=$(cut -d. -f2 <"$work/token" | tr '_-' '/+')
  case $((${#payload} % 4)) in 2) payload+='==' ;; 3) payload+='=' ;; esac
  exp=$(printf '%s' "$payload" | base64 -d 2>/dev/null | grep -oE '"exp"[[:space:]]*:[[:space:]]*[0-9]+' | grep -oE '[0-9]+$' | head -n 1) || true
  [[ $exp =~ ^[0-9]{1,12}$ ]] || return 0
  printf '%s' $((10#$exp - $(date +%s)))
}
session_name="deploy-$environment-${BITBUCKET_BUILD_NUMBER:-0}"
session_name=${session_name//[^A-Za-z0-9=,.@_-]/_}
session_name=${session_name:0:64}
# Isolate shared credentials/config and alternate endpoint settings.
AWS_CONFIG_FILE=$(native_path "$work/config")
AWS_SHARED_CREDENTIALS_FILE=$(native_path "$work/credentials")
AWS_WEB_IDENTITY_TOKEN_FILE=$(native_path "$work/token")
export AWS_CONFIG_FILE AWS_SHARED_CREDENTIALS_FILE AWS_WEB_IDENTITY_TOKEN_FILE
export AWS_ROLE_ARN="$role" AWS_ROLE_SESSION_NAME="$session_name"
export AWS_EC2_METADATA_DISABLED=true AWS_PAGER='' AWS_DEFAULT_REGION="$expected_region" AWS_IGNORE_CONFIGURED_ENDPOINT_URLS=true
unset AWS_ENDPOINT_URL AWS_ENDPOINT_URL_STS AWS_ENDPOINT_URL_CLOUDFORMATION
identity=$(aws sts get-caller-identity --query '[Account,Arn]' --output text) || die 'OIDC authentication failed'
read -r actual_account actual_arn <<<"$identity"
role_name=${role##*/}
[[ $actual_account == "$account" && $actual_arn == "arn:$partition:sts::$account:assumed-role/$role_name/"* ]] || die 'Unexpected assumed account/role identity'
if [[ $mode == auth ]]; then
  remaining=$(token_remaining)
  log "OIDC identity verified; token lifetime left: ${remaining:-unknown} s; nothing deployed"
  exit 0
fi
if [[ $mode == inspect ]]; then
  for sid in "${cat_id[@]}"; do
    status=$(stack_status "$namespace-$environment-$sid") || exit 1
    log "$sid: $status"
  done
  exit 0
fi
if [[ $mode == preflight ]]; then
  # Read-only: validates the selected stacks (catalog order) without creating any change set.
  declare -A want=()
  IFS=, read -r -a ids <<<"$3"
  for sid in "${ids[@]}"; do
    [[ -z ${want[$sid]+x} ]] || die "Duplicate preflight stack: $sid"
    want[$sid]=1
  done
  order=()
  for i in "${!cat_id[@]}"; do
    [[ -n ${want[${cat_id[i]}]+x} ]] || continue
    [[ ,${cat_envs[i]}, == *",$environment,"* ]] || die "Stack ${cat_id[i]} is disabled for $environment"
    order+=("$i")
    unset "want[${cat_id[i]}]"
  done
  ((${#want[@]} == 0)) || die "Unknown preflight stack: ${!want[*]}"
  preflight_stacks "${order[@]}" || exit 1
  log 'Preflight passed; nothing changed (not multi-stack atomicity)'
  exit 0
fi
if [[ $mode == plan ]]; then
  idx=-1
  for i in "${!cat_id[@]}"; do [[ ${cat_id[i]} != "$3" ]] || idx=$i; done
  ((idx >= 0)) || die 'Stack not in catalog'
  [[ ,${cat_envs[idx]}, == *",$environment,"* ]] || die 'Stack disabled for environment'
  stack="$namespace-$environment-${cat_id[idx]}"
  build_parameters "$idx"
  status=$(stack_status "$stack") || exit 1
  if [[ $status == NONE ]]; then change_type=CREATE
  elif healthy "$status"; then change_type=UPDATE
  else die "Target stack unhealthy: $status"; fi
  # IAM capabilities require an explicit variable set only after policy review.
  caps=()
  if [[ ${CFN_REVIEWED_IAM:-} == yes ]]; then caps=(--capabilities CAPABILITY_NAMED_IAM); fi
  arn=$(aws cloudformation create-change-set --stack-name "$stack" --change-set-name "review-$(date -u +%Y%m%d%H%M%S)-$RANDOM" --change-set-type "$change_type" --template-body "file://${cat_template[idx]}" --parameters "file://$(native_path "$work/parameters.json")" --role-arn "$execution_role" "${caps[@]}" --query Id --output text) || die 'Change-set creation failed'
  deadline=$((SECONDS+600))
  while :; do
    state=$(aws cloudformation describe-change-set --change-set-name "$arn" --query Status --output text) || die 'Cannot inspect change-set status'
    case $state in
      CREATE_COMPLETE) break ;;
      FAILED)
        # Classify empty change sets without printing service messages containing values.
        empty=$(aws cloudformation describe-change-set --change-set-name "$arn" --query "contains(StatusReason, \`\"didn't contain changes\"\`) || contains(StatusReason, \`\"No updates are to be performed\"\`)" --output text) || die 'Cannot inspect failure'
        [[ $empty == True || $empty == true ]] && { log 'Empty change set: no changes; nothing executed'; exit 0; }
        die 'Change-set creation failed; inspect in the AWS console' ;;
      CREATE_PENDING|CREATE_IN_PROGRESS) ;;
      *) die "Unexpected change-set status: $state" ;;
    esac
    ((SECONDS < deadline)) || die 'Change-set creation timeout'
    sleep 5
  done
  log "Review change set: $arn"
  inspect_change_set "$arn"
  log 'Plan only. Review every Modify and security effect, then separately authorize this exact ARN.'
  printf '%s\n' "$arn"
  exit 0
fi
arn=$3
[[ $arn == "arn:$partition:cloudformation:$expected_region:$account:changeSet/"* ]] || die 'Change-set ARN account/region mismatch'
stack=$(aws cloudformation describe-change-set --change-set-name "$arn" --query StackName --output text) || die 'Cannot identify change-set stack'
selected=0
for i in "${!cat_id[@]}"; do
  if [[ $stack == "$namespace-$environment-${cat_id[i]}" && ,${cat_envs[i]}, == *",$environment,"* ]]; then selected=1 planned_template=${cat_template[i]}; fi
done
((selected)) || die 'Change-set stack is not enabled in catalog'
# The change set must contain the validated catalog template, not only target a catalog stack.
planned_body=$(aws cloudformation get-template --change-set-name "$arn" --template-stage Original --query TemplateBody --output text) || die 'Cannot read the planned template'
[[ $planned_body == "$(tr -d '\r' <"$planned_template")" ]] || die 'Change-set template differs from the validated catalog template; plan again'
state=$(aws cloudformation describe-change-set --change-set-name "$arn" --query '[Status,ExecutionStatus]' --output text) || die 'Cannot inspect change-set execution contract'
[[ $state == $'CREATE_COMPLETE\tAVAILABLE' ]] || die 'Change set unavailable'
actual_execution_role=$(aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].RoleARN' --output text) || die 'Cannot inspect stack ExecutionRole'
[[ $actual_execution_role == "$execution_role" ]] || die 'Unexpected stack ExecutionRole; use the separately authorized role migration procedure'
restriction=reviewed
[[ $mode != execute-additions ]] || restriction=add-only
inspect_change_set "$arn" "$restriction"
remaining=$(token_remaining)
[[ -z $remaining || $remaining -ge 120 ]] || die "OIDC token expires in ${remaining}s; rerun the step before executing"
aws cloudformation execute-change-set --change-set-name "$arn" --no-disable-rollback >/dev/null || die 'Change-set execution failed'
deadline=$((SECONDS+3600))
while :; do
  if ! status=$(stack_status "$stack"); then
    remaining=$(token_remaining)
    [[ -z $remaining || $remaining -gt 0 ]] || die "AWS call failed after the OIDC token expired while $stack was executing (credentials cannot be renewed); the operation continues in AWS: run the inspect pipeline before any retry"
    exit 1
  fi
  case $status in
    CREATE_COMPLETE|UPDATE_COMPLETE|IMPORT_COMPLETE)
      execution=$(aws cloudformation describe-change-set --change-set-name "$arn" --query ExecutionStatus --output text) || die "Cannot inspect execution result"
      if [[ $execution == EXECUTE_COMPLETE ]]; then log "$stack: $status"; exit 0; fi ;;
    *_IN_PROGRESS) ;;
    *) die "Stack failed or rolled back: $status; later stacks must not run" ;;
  esac
  ((SECONDS < deadline)) || die 'Stack completion timeout; inspect AWS before any retry'
  sleep 10
done
