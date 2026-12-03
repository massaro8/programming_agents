#!/usr/bin/env bash
# AR-CF-FINAL-003 sandbox package, classes READ-ONLY and SIMULATION only.
# Creates, changes and deletes nothing. Run with operator credentials of a SANDBOX account after the
# bootstrap stack of <environment> exists. Needs AWS CLI v2 and these read permissions:
# sts:GetCallerIdentity, iam:ListOpenIDConnectProviders, iam:GetOpenIDConnectProvider, iam:GetRole,
# iam:ListRolePolicies, iam:GetRolePolicy, iam:SimulatePrincipalPolicy, cloudformation:DescribeStacks.
#
# Usage: readonly_checks.sh <namespace> <environment> <region>
# Prints PASS/FAIL lines; exits non-zero on any FAIL. Prints no token, key or credential.
set -euo pipefail
ns=${1:?namespace} env=${2:?environment} region=${3:?region}
export AWS_PAGER='' AWS_REGION=$region AWS_DEFAULT_REGION=$region
failures=0
result() { if [[ $1 == ok ]]; then printf 'PASS %s\n' "$2"; else printf 'FAIL %s\n' "$2"; failures=$((failures + 1)); fi; }

# READ-ONLY: identity, provider, roles, bootstrap stack.
read -r account caller < <(aws sts get-caller-identity --query '[Account,Arn]' --output text)
printf 'INFO account %s, caller %s, region %s\n' "$account" "${caller##*/}" "$region"
partition=$(aws sts get-caller-identity --query Arn --output text | cut -d: -f2)
stack="$ns-$env-bootstrap"
outputs=$(aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output text)
deployment_role=$(awk '$1 == "DeploymentRoleArn" {print $2}' <<<"$outputs")
execution_role=$(awk '$1 == "ExecutionRoleArn" {print $2}' <<<"$outputs")
[[ -n $deployment_role && -n $execution_role ]] && result ok "bootstrap outputs present" || result fail "bootstrap outputs present"
protection=$(aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].EnableTerminationProtection' --output text)
[[ $protection == True ]] && result ok "termination protection on $stack" || result fail "termination protection on $stack ($protection)"

trust=$(aws iam get-role --role-name "${deployment_role##*/}" --query 'Role.AssumeRolePolicyDocument' --output json)
provider=$(grep -o 'arn:[^"]*:oidc-provider/[^"]*' <<<"$trust" | head -n 1 || true)
[[ -n $provider ]] && result ok "deployment role trusts an OIDC provider" || result fail "deployment role trusts an OIDC provider"
if [[ -n $provider ]]; then
  audiences=$(aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider" --query 'ClientIDList' --output text)
  grep -Eq 'ari:cloud:bitbucket::workspace/[0-9a-fA-F-]{36}' <<<"$audiences" && result ok "provider audience is a Bitbucket workspace UUID" || result fail "provider audience is a Bitbucket workspace UUID"
fi
grep -q 'sts:AssumeRoleWithWebIdentity' <<<"$trust" && ! grep -q '"sts:AssumeRole"' <<<"$trust" && result ok "trust allows web identity only" || result fail "trust allows web identity only"
grep -Eq ':sub": *"\{[0-9a-fA-F-]{36}\}:\{[0-9a-fA-F-]{36}\}:\*"' <<<"$trust" && result ok "sub pinned to {repository}:{environment}:*" || result fail "sub pinned to {repository}:{environment}:*"
grep -Eq ':aud": *"ari:cloud:bitbucket::workspace/[0-9a-fA-F-]{36}"' <<<"$trust" && result ok "aud pinned to the workspace" || result fail "aud pinned to the workspace"

# SIMULATION: IAM policy simulator (identity policies, boundary included). Read-only API.
stack_arn="arn:$partition:cloudformation:$region:$account:stack/$ns-$env-example/00000000-0000-0000-0000-000000000000"
bootstrap_arn="arn:$partition:cloudformation:$region:$account:stack/$stack/00000000-0000-0000-0000-000000000000"
simulate() { # expected principal action resource [context entries...]
  local expected=$1 principal=$2 action=$3 resource=$4 decision
  shift 4
  local context=()
  (($# == 0)) || context=(--context-entries "$@")
  decision=$(aws iam simulate-principal-policy --policy-source-arn "$principal" --action-names "$action" \
    --resource-arns "$resource" "${context[@]}" --query 'EvaluationResults[0].EvalDecision' --output text)
  [[ $decision == "$expected" ]] && result ok "$action -> $decision (${*:-no context})" || result fail "$action expected $expected, got $decision (${*:-no context})"
}
entry() { printf 'ContextKeyName=%s,ContextKeyValues=%s,ContextKeyType=%s' "$1" "$2" "$3"; }
other_role="arn:$partition:iam::$account:role/not-the-execution-role"
simulate allowed "$deployment_role" cloudformation:CreateChangeSet "$stack_arn" "$(entry cloudformation:RoleArn "$execution_role" string)" "$(entry cloudformation:ChangeSetName review-1 string)"
simulate implicitDeny "$deployment_role" cloudformation:CreateChangeSet "$stack_arn" "$(entry cloudformation:RoleArn "$other_role" string)" "$(entry cloudformation:ChangeSetName review-1 string)"
simulate implicitDeny "$deployment_role" cloudformation:CreateChangeSet "$stack_arn" "$(entry cloudformation:ChangeSetName review-1 string)"
simulate implicitDeny "$deployment_role" cloudformation:CreateChangeSet "$stack_arn" "$(entry cloudformation:RoleArn "$execution_role" string)" "$(entry cloudformation:ChangeSetName other string)"
simulate allowed "$deployment_role" cloudformation:ExecuteChangeSet "$stack_arn" "$(entry cloudformation:ChangeSetName review-1 string)"
simulate implicitDeny "$deployment_role" cloudformation:ExecuteChangeSet "$stack_arn" "$(entry cloudformation:ChangeSetName operator-change string)"
simulate explicitDeny "$deployment_role" cloudformation:ExecuteChangeSet "$bootstrap_arn" "$(entry cloudformation:ChangeSetName review-1 string)"
simulate implicitDeny "$deployment_role" cloudformation:DeleteStack "$stack_arn"
simulate implicitDeny "$deployment_role" iam:PassRole "$other_role"
bucket="arn:$partition:s3:::$ns-$env-example"
simulate allowed "$execution_role" s3:PutBucketPolicy "$bucket" "$(entry aws:ResourceAccount "$account" string)"
simulate implicitDeny "$execution_role" s3:PutBucketPolicy "$bucket" "$(entry aws:ResourceAccount 111111111111 string)"
simulate implicitDeny "$execution_role" iam:CreateRole "arn:$partition:iam::$account:role/$ns/$env/workload/x"
simulate explicitDeny "$execution_role" iam:PutRolePolicy "${deployment_role}"

printf '%s failure(s)\n' "$failures"
((failures == 0))
