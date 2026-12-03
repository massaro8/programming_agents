#!/usr/bin/env bash
# AWS CLI simulator for bootstrap tests: no network, credentials or real AWS executable.
set -euo pipefail
printf '%s\n' "$*" >>"$MOCK_LOG"
[[ $1 != --cli-connect-timeout ]] || shift 4
service=$1 operation=$2
shift 2
query=''
while (($#)); do
  case $1 in
    --query) query=$2; shift 2 ;;
    --description) printf '%s\n' "$2" >"${MOCK_LOG}.description"; shift 2 ;;
    --template-body) cp -- "${2#file://}" "${MOCK_LOG}.template"; shift 2 ;;
    --parameters) cp -- "${2#file://}" "${MOCK_LOG}.parameters"; shift 2 ;;
    *) shift ;;
  esac
done
case "$service/$operation" in
  s3control/get-public-access-block) printf '%s\n' "${MOCK_BPA:-True	True	True	True}" ;;
  iam/list-open-id-connect-providers) printf '%s\n' "${MOCK_PROVIDERS:-}" ;;
  iam/get-open-id-connect-provider) printf '%s\n' "${MOCK_CLIENT_IDS:-}" ;;
  iam/create-open-id-connect-provider) printf '%s\n' 'arn:aws:iam::123456789012:oidc-provider/created' ;;
  sts/get-caller-identity) printf '%s\r\n' "${MOCK_ACCOUNT:-123456789012}" ;;
  cloudformation/describe-stacks)
    if [[ ${MOCK_DENIED:-0} == 1 ]]; then echo 'AccessDenied' >&2; exit 1; fi
    if [[ ${MOCK_STATUS:-NONE} == NONE ]]; then echo 'ValidationError: Stack with id x does not exist' >&2; exit 254; fi
    if [[ $query == *TerminationProtection* ]]; then printf '%s\n' "${MOCK_PROTECTED:-True}"; exit 0; fi
    printf '%s\n' "$MOCK_STATUS" ;;
  cloudformation/create-change-set) printf '%s\n' 'arn:aws:cloudformation:eu-west-1:123456789012:changeSet/bootstrap/unique' ;;
  cloudformation/describe-change-set)
    case $query in
      Status) echo CREATE_COMPLETE ;;
      StackName) printf '%s\n' "${MOCK_STACK:-example-sandbox-bootstrap}" ;;
      '[Status,ExecutionStatus]') printf 'CREATE_COMPLETE\tAVAILABLE\n' ;;
      Description)
        if [[ -n ${MOCK_DESCRIPTION:-} ]]; then printf '%s\n' "$MOCK_DESCRIPTION"
        elif [[ -f ${MOCK_LOG}.description ]]; then cat "${MOCK_LOG}.description"
        else echo None; fi ;;
      length*) printf '%s\n' "${MOCK_UNSUPPORTED:-0}" ;;
      *Parameters*)
        if [[ -n ${MOCK_PLANNED_PARAMETERS:-} ]]; then printf '%b\n' "$MOCK_PLANNED_PARAMETERS"
        else
          grep -o '"ParameterKey":"[^"]*","ParameterValue":"[^"]*"' "${MOCK_LOG}.parameters" \
            | sed -E 's/"ParameterKey":"([^"]*)","ParameterValue":"([^"]*)"/\1\t\2/' | sort
          printf 'WorkloadServicePrincipals\tec2.amazonaws.com\n'
        fi ;;
      *ResourceChange*) printf '%b\n' "${MOCK_CHANGES:-Add\tDeploymentRole\tAWS::IAM::Role\tNone}" ;;
      *) echo "Unexpected query: $query" >&2; exit 99 ;;
    esac ;;
  cloudformation/get-template)
    if [[ -n ${MOCK_TEMPLATE_BODY:-} ]]; then cat -- "$MOCK_TEMPLATE_BODY"; else cat -- "${MOCK_LOG}.template"; fi ;;
  cloudformation/execute-change-set) ;;
  cloudformation/update-termination-protection) ;;
  *) echo "Unexpected fake AWS operation: $service/$operation" >&2; exit 99 ;;
esac
