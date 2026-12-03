#!/usr/bin/env bash
# Operator-run IAM bootstrap of the deployment identities of one environment.
# Uses the operator's own AWS credentials (never the CI role) and the template
# stacks/bootstrap/deployment-identities.yaml, which is outside the catalog.
#
#   bootstrap.sh check                                   offline static preflight only
#   bootstrap.sh status <env>                            read-only setup plan: what exists in the
#                                                        account and what is still missing
#   bootstrap.sh provider <env> --authorize-create       create the Bitbucket OIDC identity provider
#                                                        if (and only if) it does not exist yet
#   bootstrap.sh plan <env> --authorize-plan             preflight, then create a change set
#   bootstrap.sh apply <env> <arn> --authorize-execution <arn>
#                                                        re-run preflight, verify the change set
#                                                        matches this template and parameters,
#                                                        then execute it
#   bootstrap.sh deploy <env> --authorize-deploy         plan + apply in one run (no pause for
#                                                        human review; every automatic gate stays)
#
# Every mode runs the same static preflight (cfn-lint, Guard security + bootstrap
# rules, template checks) before any AWS write. Privilege escalation in the
# template (administrator actions, unbounded workload roles, a deployment role able
# to change IAM or the bootstrap stack) is therefore rejected before create-change-set
# and again before execute-change-set. Remove, replacement, import and nested
# changes are always refused. Environment: BOOTSTRAP_OIDC_PROVIDER_ARN,
# BOOTSTRAP_OIDC_AUDIENCE, BOOTSTRAP_OIDC_SUBJECT and the account variable named
# in deployment/environments.conf. Values are never printed or stored in Git.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$repo"
source scripts/cfn_lib.sh
infra=''
[[ ! -d infrastructure ]] || infra='infrastructure/'
template="${infra}stacks/bootstrap/deployment-identities.yaml"
placeholder=REPLACE_WITH_WORKSPACE

preflight() {
  local python
  python=$("${PYTHON:-python}" -c 'import sys; from pathlib import Path; sys.path.insert(0, "scripts"); sys.dont_write_bytecode = True; from infrastructure_tools import find_yaml_python; print(find_yaml_python(Path(".").resolve()) or "")') || die 'Cannot locate Python for preflight'
  [[ -n $python ]] || die 'Preflight needs cfn-lint/PyYAML: run python scripts/project.py bootstrap'
  "$python" scripts/template_checks.py preflight "$template" || die 'Static preflight failed: nothing was sent to AWS'
}

mode=${1:-}
case $mode in
  check) (($# == 1)) || die 'Usage: bootstrap.sh check'; preflight; exit 0 ;;
  plan) (($# == 3)) && [[ $3 == --authorize-plan ]] || die 'Usage: bootstrap.sh plan <environment> --authorize-plan (AWS write)' ;;
  apply) (($# == 5)) && [[ $4 == --authorize-execution && $5 == "$3" ]] || die 'Usage: bootstrap.sh apply <environment> <change-set-arn> --authorize-execution <same-arn>' ;;
  deploy) (($# == 3)) && [[ $3 == --authorize-deploy ]] || die 'Usage: bootstrap.sh deploy <environment> --authorize-deploy' ;;
  status) (($# == 2)) || die 'Usage: bootstrap.sh status <environment> (read only)' ;;
  provider) (($# == 3)) && [[ $3 == --authorize-create ]] || die 'Usage: bootstrap.sh provider <environment> --authorize-create (AWS write when missing)' ;;
  -h|--help|help)
    printf '%s\n' 'Usage: bash scripts/bootstrap.sh <mode> [<env>] [flags]' \
      '  check                         offline checks of the bootstrap template' \
      '  status <env>                  read-only AWS report (operator credentials)' \
      '  provider <env> --authorize-create   create the IAM OIDC provider if missing' \
      '  plan <env> --authorize-plan   create a reviewable change set' \
      '  apply <env> <arn> --authorize-execution <arn>   execute the reviewed change set' \
      '  deploy <env> --authorize-deploy   plan and apply without a review pause' \
      'Guide: docs/infrastructure/AWS_SETUP.md'
    exit 0 ;;
  *) die 'IAM bootstrap is explicit. Modes: check, status, provider, plan, apply, deploy; see docs/infrastructure/AWS_SETUP.md' ;;
esac
environment=$2
[[ $environment =~ ^[a-z][a-z0-9-]*$ ]] || die 'Explicit environment required'

# Configuration problems are reported before anything else touches AWS.
safe_file "${infra}deployment/environments.conf"
found=0
prefixes=()
while IFS= read -r line || [[ -n $line ]]; do
  line=${line%$'\r'}
  [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
  read -r _branch env account_ref region role_ref execution_ref prefix extra <<<"$line"
  [[ -n $prefix && -z $extra ]] || die 'Deployment configuration requires seven columns'
  prefixes+=("$prefix-$env-")
  if [[ $env == "$environment" ]]; then
    [[ $account_ref =~ ^[A-Z][A-Z0-9_]*$ && $region =~ ^[a-z]{2}(-[a-z]+)+-[0-9]+$ && $prefix =~ ^[a-z][a-z0-9-]*$ && ${#prefix} -le 24 ]] || die 'Invalid environment configuration'
    account=${!account_ref:-} expected_region=$region namespace=$prefix found=1
    selected_account_ref=$account_ref selected_role_ref=$role_ref selected_execution_ref=$execution_ref
  fi
done <"${infra}deployment/environments.conf"
((found)) || die "Environment $environment is not configured in deployment/environments.conf"
# IAM and stack patterns are <namespace>-<environment>-*: one environment's prefix must never cover another's.
for a in "${prefixes[@]}"; do
  for b in "${prefixes[@]}"; do
    [[ $a == "$b" || $b != "$a"* ]] || die "Environments with overlapping stack prefixes: ${a%-} and ${b%-} (rename one)"
  done
done
[[ ${account:-} =~ ^[0-9]{12}$ ]] || die "Expected account variable is unset or invalid: export $selected_account_ref=<12-digit account ID>"
command -v aws >/dev/null || die 'Missing AWS CLI v2'
uuid='\{[0-9a-fA-F-]{36}\}'
# The audience shown by Bitbucket carries the workspace UUID without braces.
bare_uuid='[0-9a-fA-F-]{36}'
stack="$namespace-$environment-bootstrap"
# The issuer is the condition-key prefix of the template (host/path without https://).
issuer=$(grep -o 'api\.bitbucket\.org/2\.0/workspaces/[^/]*/pipelines-config/identity/oidc' "$template" | head -n 1 || true)
if [[ $mode == status || $mode == provider ]]; then
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  export AWS_DEFAULT_REGION="$expected_region" AWS_PAGER=''
  identity=$(aws sts get-caller-identity --query Account --output text) || die 'Operator authentication failed (run aws login or configure a profile)'
  [[ $identity == "$account" ]] || die 'Operator credentials belong to an unexpected account'
  partition=aws
  [[ $expected_region != cn-* ]] || partition=aws-cn
  [[ $expected_region != us-gov-* ]] || partition=aws-us-gov
  provider_arn=''
  if [[ -n $issuer && $issuer != *"$placeholder"* ]]; then
    providers=$(aws iam list-open-id-connect-providers --query 'OpenIDConnectProviderList[].Arn' --output text) || die 'Cannot list IAM OIDC providers (iam:ListOpenIDConnectProviders)'
    for candidate in $providers; do
      [[ $candidate != "arn:$partition:iam::$account:oidc-provider/$issuer" ]] || provider_arn=$candidate
    done
  fi
fi
if [[ $mode == provider ]]; then
  [[ -n $issuer && $issuer != *"$placeholder"* ]] || die "Replace $placeholder in $template with the Bitbucket workspace slug first"
  [[ ${BOOTSTRAP_OIDC_AUDIENCE:-} =~ ^ari:cloud:bitbucket::workspace/$bare_uuid$ ]] || die 'Set BOOTSTRAP_OIDC_AUDIENCE to the Audience shown in Repository settings > Pipelines > OpenID Connect'
  if [[ -n $provider_arn ]]; then
    clients=$(aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider_arn" --query 'ClientIDList' --output text) || die 'Cannot read the existing provider'
    [[ " $clients " == *[[:space:]]"$BOOTSTRAP_OIDC_AUDIENCE"[[:space:]]* ]] || die 'The provider exists without this audience; it is shared account configuration: add the audience deliberately (aws iam add-client-id-to-open-id-connect-provider) after review'
    log "OIDC provider already exists for this workspace and audience; reused, nothing created."
    log "Set BOOTSTRAP_OIDC_PROVIDER_ARN to: $provider_arn"
    exit 0
  fi
  # The thumbprint is optional for providers whose certificate chains to a trusted root CA.
  created=$(aws iam create-open-id-connect-provider --url "https://$issuer" --client-id-list "$BOOTSTRAP_OIDC_AUDIENCE" --query OpenIDConnectProviderArn --output text 2>"$work/error") || {
    grep -q EntityAlreadyExists "$work/error" || die 'Provider creation failed (iam:CreateOpenIDConnectProvider)'
    die 'Provider created concurrently by someone else; run status and reuse it'
  }
  log "Created OIDC provider. Set BOOTSTRAP_OIDC_PROVIDER_ARN to: $created"
  exit 0
fi
if [[ $mode == status ]]; then
  todo=0
  report() { printf '%-9s %s\n' "$1" "$2"; [[ $1 == OK ]] || todo=$((todo+1)); }
  report OK "operator credentials for the expected account ($selected_account_ref), region $expected_region"
  if [[ -z $issuer || $issuer == *"$placeholder"* ]]; then
    report MANUAL "replace $placeholder in $template with the Bitbucket workspace slug"
  elif [[ -n $provider_arn ]]; then
    report OK "IAM OIDC provider exists for $issuer (reuse it; never create a second one)"
  else
    report CREATE "IAM OIDC provider missing: bash scripts/bootstrap.sh provider $environment --authorize-create"
  fi
  for key in BOOTSTRAP_OIDC_AUDIENCE BOOTSTRAP_OIDC_SUBJECT BOOTSTRAP_OIDC_PROVIDER_ARN; do
    [[ -n ${!key:-} ]] && report OK "$key set" || report MANUAL "export $key (see docs/START_HERE.md)"
  done
  status=$(stack_status "$stack") || exit 1
  if [[ $status == NONE ]]; then
    report CREATE "bootstrap stack $stack missing: bash scripts/bootstrap.sh plan $environment --authorize-plan, review, then apply"
  elif healthy "$status"; then
    report OK "bootstrap stack $stack: $status (update it only through plan/apply)"
    protected=$(aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].EnableTerminationProtection' --output text) || die 'Cannot read termination protection'
    [[ $protected == True || $protected == true ]] && report OK 'termination protection enabled' || report MANUAL 'enable termination protection on the bootstrap stack'
  else
    report BLOCKED "bootstrap stack $stack is $status: inspect events in the console before any change"
  fi
  for ref in "$selected_role_ref" "$selected_execution_ref"; do
    [[ -n ${!ref:-} ]] && report OK "CI variable $ref is known locally" || report MANUAL "set deployment variable $ref in the CI provider (value: bootstrap stack output)"
  done
  bpa=$(aws s3control get-public-access-block --account-id "$account" --query 'PublicAccessBlockConfiguration.[BlockPublicAcls,IgnorePublicAcls,BlockPublicPolicy,RestrictPublicBuckets]' --output text 2>/dev/null || true)
  [[ $bpa =~ ^(True|true)[[:space:]]+(True|true)[[:space:]]+(True|true)[[:space:]]+(True|true)$ ]] && report OK 'account-level S3 Block Public Access enabled' || report MANUAL 'enable account-level S3 Block Public Access (prerequisite: the execution role can change bucket settings)'
  report VERIFY "run the test-$environment-oidc custom pipeline (authentication only; not a least-privilege proof)"
  log "Setup plan: $todo item(s) open; nothing was changed."
  exit 0
fi
! grep -q "$placeholder" "$template" || die "Replace $placeholder in $template before planning"
for key in BOOTSTRAP_OIDC_PROVIDER_ARN BOOTSTRAP_OIDC_AUDIENCE BOOTSTRAP_OIDC_SUBJECT; do
  [[ -n ${!key:-} ]] || die "Missing $key"
done
[[ $BOOTSTRAP_OIDC_SUBJECT =~ ^$uuid:$uuid:\*$ ]] || die 'OIDC subject must be {repository-uuid}:{deployment-environment-uuid}:* (one repository, one deployment environment)'
[[ $BOOTSTRAP_OIDC_AUDIENCE =~ ^ari:cloud:bitbucket::workspace/$bare_uuid$ ]] || die 'OIDC audience must be ari:cloud:bitbucket::workspace/<workspace-uuid> (exactly as shown by Bitbucket, no braces)'
[[ $BOOTSTRAP_OIDC_PROVIDER_ARN =~ ^arn:aws[a-z-]*:iam::$account:oidc-provider/.+$ ]] || die 'OIDC provider must belong to the expected account'
[[ $BOOTSTRAP_OIDC_PROVIDER_ARN == *":oidc-provider/$issuer" ]] || die 'OIDC provider ARN does not match the workspace issuer in the bootstrap template'

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
umask 077
json() { local v=$1; [[ $v != *[$'\001'-$'\037']* ]] || die 'Unsupported control character'; v=${v//\\/\\\\}; printf '%s' "${v//\"/\\\"}"; }
printf '[{"ParameterKey":"EnvironmentName","ParameterValue":"%s"},{"ParameterKey":"Namespace","ParameterValue":"%s"},{"ParameterKey":"OidcProviderArn","ParameterValue":"%s"},{"ParameterKey":"OidcAudience","ParameterValue":"%s"},{"ParameterKey":"OidcSubject","ParameterValue":"%s"}]\n' \
  "$environment" "$namespace" "$(json "$BOOTSTRAP_OIDC_PROVIDER_ARN")" "$(json "$BOOTSTRAP_OIDC_AUDIENCE")" "$(json "$BOOTSTRAP_OIDC_SUBJECT")" >"$work/parameters.json"
# Binds a change set to the exact template and parameters that passed preflight.
fingerprint="repository-bootstrap sha256=$(cat "$template" "$work/parameters.json" | tr -d '\r' | sha256sum | cut -d' ' -f1)"

export AWS_DEFAULT_REGION="$expected_region" AWS_PAGER=''
identity=$(aws sts get-caller-identity --query Account --output text) || die 'Operator authentication failed (run aws login or configure a profile)'
[[ $identity == "$account" ]] || die 'Operator credentials belong to an unexpected account'

plan() {
  local status change_type arn state deadline
  preflight
  status=$(stack_status "$stack") || exit 1
  if [[ $status == NONE ]]; then change_type=CREATE
  elif healthy "$status"; then change_type=UPDATE
  else die "Bootstrap stack unhealthy: $status"; fi
  arn=$(aws cloudformation create-change-set --stack-name "$stack" --change-set-name "bootstrap-$(date -u +%Y%m%d%H%M%S)-$RANDOM" \
    --change-set-type "$change_type" --template-body "file://$(native_path "$template")" \
    --parameters "file://$(native_path "$work/parameters.json")" --capabilities CAPABILITY_NAMED_IAM \
    --description "$fingerprint" --query Id --output text) || die 'Change-set creation failed'
  deadline=$((SECONDS+600))
  while :; do
    state=$(aws cloudformation describe-change-set --change-set-name "$arn" --query Status --output text) || die 'Cannot inspect change-set status'
    case $state in
      CREATE_COMPLETE) break ;;
      FAILED) die 'Change set failed (an unchanged template produces no change set); inspect it in the AWS console' ;;
      CREATE_PENDING|CREATE_IN_PROGRESS) ;;
      *) die "Unexpected change-set status: $state" ;;
    esac
    ((SECONDS < deadline)) || die 'Change-set creation timeout'
    sleep 5
  done
  log 'PRIVILEGED CHANGE: bootstrap changes deployment identities. Review every IAM change.'
  inspect_change_set "$arn" reviewed
  printf '%s\n' "$arn"
}

apply() {
  local arn=$1 state status deadline description
  [[ $arn =~ ^arn:aws[a-z-]*:cloudformation:$expected_region:$account:changeSet/ ]] || die 'Change-set ARN account/region mismatch'
  [[ $(aws cloudformation describe-change-set --change-set-name "$arn" --query StackName --output text) == "$stack" ]] || die 'Change set does not belong to the bootstrap stack'
  state=$(aws cloudformation describe-change-set --change-set-name "$arn" --query '[Status,ExecutionStatus]' --output text) || die 'Cannot inspect change set'
  [[ $state == $'CREATE_COMPLETE\tAVAILABLE' ]] || die 'Change set unavailable'
  description=$(aws cloudformation describe-change-set --change-set-name "$arn" --query Description --output text) || die 'Cannot inspect change set'
  [[ $description == "$fingerprint" ]] || die 'Change set was not planned from this template and these parameters; plan again'
  # The description is only a label: compare what the change set really contains.
  planned_body=$(aws cloudformation get-template --change-set-name "$arn" --template-stage Original --query TemplateBody --output text | tr -d '\r') || die 'Cannot read the planned template'
  [[ $planned_body == "$(tr -d '\r' <"$template")" ]] || die 'Change-set template differs from the local template; plan again'
  planned_parameters=$(aws cloudformation describe-change-set --change-set-name "$arn" --query 'sort_by(Parameters,&ParameterKey)[].[ParameterKey,ParameterValue]' --output text | tr -d '\r' | cat) || die 'Cannot read the planned parameters'
  [[ $planned_parameters == "$(printf '%s\t%s\n' EnvironmentName "$environment" Namespace "$namespace" OidcAudience "$BOOTSTRAP_OIDC_AUDIENCE" OidcProviderArn "$BOOTSTRAP_OIDC_PROVIDER_ARN" OidcSubject "$BOOTSTRAP_OIDC_SUBJECT" WorkloadServicePrincipals ec2.amazonaws.com)" ]] || die 'Change-set parameters differ from the current configuration; plan again'
  preflight
  inspect_change_set "$arn" reviewed
  aws cloudformation execute-change-set --change-set-name "$arn" --no-disable-rollback >/dev/null || die 'Change-set execution failed'
  deadline=$((SECONDS+1800))
  while :; do
    status=$(stack_status "$stack") || exit 1
    case $status in
      CREATE_COMPLETE|UPDATE_COMPLETE) break ;;
      *_IN_PROGRESS) ;;
      *) die "Bootstrap stack failed or rolled back: $status" ;;
    esac
    ((SECONDS < deadline)) || die 'Bootstrap completion timeout; inspect AWS before any retry'
    sleep 10
  done
  aws cloudformation update-termination-protection --stack-name "$stack" --enable-termination-protection >/dev/null || die 'Cannot enable termination protection'
  log "$stack: $status (termination protection enabled). Copy the role ARNs from its outputs into the CI variables."
}

case $mode in
  plan) plan ;;
  apply) apply "$3" ;;
  deploy) arn=$(plan); [[ -n $arn ]] || die 'No change set'; apply "$arn" ;;
esac
