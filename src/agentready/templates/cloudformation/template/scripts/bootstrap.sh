#!/usr/bin/env bash
# Operator-run IAM bootstrap of the deployment identities of one environment.
# Uses the operator's own AWS credentials (never the CI role) and the template
# stacks/bootstrap/deployment-identities.yaml, which is outside the catalog.
#
#   bootstrap.sh check                                   offline static preflight only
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
  *) die 'IAM bootstrap is explicit. Modes: check, plan, apply, deploy; see docs/infrastructure/ENGINEERING.md' ;;
esac
environment=$2
[[ $environment =~ ^[a-z][a-z0-9-]*$ ]] || die 'Explicit environment required'

# Configuration problems are reported before anything else touches AWS.
safe_file "${infra}deployment/environments.conf"
found=0
while IFS= read -r line || [[ -n $line ]]; do
  line=${line%$'\r'}
  [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
  read -r _branch env account_ref region _role _execution prefix extra <<<"$line"
  [[ -n $prefix && -z $extra ]] || die 'Deployment configuration requires seven columns'
  if [[ $env == "$environment" ]]; then
    [[ $account_ref =~ ^[A-Z][A-Z0-9_]*$ && $region =~ ^[a-z]{2}(-[a-z]+)+-[0-9]+$ && $prefix =~ ^[a-z][a-z0-9-]*$ && ${#prefix} -le 24 ]] || die 'Invalid environment configuration'
    account=${!account_ref:-} expected_region=$region namespace=$prefix found=1
  fi
done <"${infra}deployment/environments.conf"
((found)) || die "Environment $environment is not configured in deployment/environments.conf"
[[ ${account:-} =~ ^[0-9]{12}$ ]] || die 'Expected account variable is unset or invalid'
! grep -q "$placeholder" "$template" || die "Replace $placeholder in $template before planning"
for key in BOOTSTRAP_OIDC_PROVIDER_ARN BOOTSTRAP_OIDC_AUDIENCE BOOTSTRAP_OIDC_SUBJECT; do
  [[ -n ${!key:-} ]] || die "Missing $key"
done
[[ $BOOTSTRAP_OIDC_SUBJECT != \** && $BOOTSTRAP_OIDC_SUBJECT == *:* ]] || die 'OIDC subject must pin repository and deployment environment'
[[ $BOOTSTRAP_OIDC_PROVIDER_ARN =~ ^arn:aws[a-z-]*:iam::$account:oidc-provider/.+$ ]] || die 'OIDC provider must belong to the expected account'
command -v aws >/dev/null || die 'Missing AWS CLI v2'

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
umask 077
stack="$namespace-$environment-bootstrap"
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
  planned=$(aws cloudformation get-template --change-set-name "$arn" --template-stage Original --query TemplateBody --output text | tr -d '\r') || die 'Cannot read the planned template'
  [[ $planned == "$(tr -d '\r' <"$template")" ]] || die 'Change-set template differs from the local template; plan again'
  planned=$(aws cloudformation describe-change-set --change-set-name "$arn" --query 'sort_by(Parameters,&ParameterKey)[].[ParameterKey,ParameterValue]' --output text | tr -d '\r' | grep -v '^WorkloadServicePrincipals') || die 'Cannot read the planned parameters'
  [[ $planned == "$(printf '%s\t%s\n' EnvironmentName "$environment" Namespace "$namespace" OidcAudience "$BOOTSTRAP_OIDC_AUDIENCE" OidcProviderArn "$BOOTSTRAP_OIDC_PROVIDER_ARN" OidcSubject "$BOOTSTRAP_OIDC_SUBJECT")" ]] || die 'Change-set parameters differ from the current configuration; plan again'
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
