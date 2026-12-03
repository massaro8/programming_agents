#!/usr/bin/env bash
# AWS CLI simulator: no network, credentials or real AWS executable.
set -euo pipefail
printf '%s\n' "$*" >>"$MOCK_LOG"
[[ $1 != --cli-connect-timeout ]] || shift 4
service=$1 operation=$2
shift 2
query='' stack='' template=''
while (($#)); do
  case $1 in --query) query=$2; shift 2 ;; --stack-name) stack=$2; shift 2 ;; --template-body) template=${2#file://}; shift 2 ;; *) shift ;; esac
done
# Evaluate the engine's exact change-set query on a recorded describe-change-set response.
# Unsupported queries exit 99 so any engine query change breaks the tests instead of passing silently.
changeset_json_query() {
  local py helper=${MOCK_QUERY_HELPER:?} json=$MOCK_CHANGESET_JSON
  if command -v cygpath >/dev/null; then helper=$(cygpath -m "$helper"); json=$(cygpath -m "$json"); fi
  for py in python3 python py; do
    if command -v "$py" >/dev/null && "$py" -c 'import sys' 2>/dev/null; then "$py" "$helper" "$json" "$query"; return; fi
  done
  echo 'No Python interpreter for the change-set query simulator' >&2; return 98
}
case "$service/$operation" in
  sts/get-caller-identity) printf '%s\t%s\r\n' "${MOCK_ACCOUNT:-123456789012}" "${MOCK_IDENTITY:-arn:aws:sts::123456789012:assumed-role/deploy/session}" ;;
  cloudformation/validate-template)
    # A <template>.params file (tab-separated Key, Default, NoEcho rows) overrides MOCK_PARAMETERS per template.
    if [[ -f ${template}.params ]]; then cat "${template}.params"; exit 0; fi
    printf '%b\n' "${MOCK_PARAMETERS:-EnvironmentName\tNone\tFalse}" ;;
  cloudformation/describe-stacks)
    if [[ ${MOCK_DENIED:-0} == 1 ]]; then echo 'AccessDenied' >&2; exit 1; fi
    if [[ ${MOCK_MISSING:-0} == 1 ]]; then echo 'ValidationError: Stack does not exist' >&2; exit 1; fi
    if [[ $query == *RoleARN* ]]; then printf "%s\n" "${MOCK_EXECUTION_ROLE:-arn:aws:iam::123456789012:role/execute}"; exit 0; fi
    if [[ $query == *Outputs* ]]; then printf '%b\n' "${MOCK_OUTPUTS:-NetworkId\tvpc-example}"
    else printf '%s\r\n' "${MOCK_STATUS:-UPDATE_COMPLETE}"; fi ;;
  cloudformation/create-change-set) printf '%s\n' "$stack" >"${MOCK_LOG}.stack"; printf '%s\n' "$PWD/$template" >"${MOCK_LOG}.template"; printf '%s\n' 'arn:aws:cloudformation:eu-west-1:123456789012:changeSet/review/unique' ;;
  cloudformation/describe-change-set)
    case $query in
      Status) printf '%s\n' "${MOCK_CHANGE_STATUS:-CREATE_COMPLETE}" ;;
      StackName) if [[ -f ${MOCK_LOG}.stack ]]; then cat "${MOCK_LOG}.stack"; else printf '%s\n' project-sandbox-artifact-storage; fi ;;
      ExecutionStatus) echo EXECUTE_COMPLETE ;;
      '[Status,ExecutionStatus]') printf 'CREATE_COMPLETE\tAVAILABLE\n' ;;
      *StatusReason*) printf '%s\n' "${MOCK_EMPTY:-False}" ;;
      length*) if [[ -n ${MOCK_CHANGESET_JSON:-} ]]; then changeset_json_query; else printf '%s\n' "${MOCK_UNSUPPORTED:-0}"; fi ;;
      *) if [[ -n ${MOCK_CHANGESET_JSON:-} ]]; then changeset_json_query; else printf '%b\n' "${MOCK_CHANGES:-Modify\tArtifacts\tAWS::S3::Bucket\tFalse}"; fi ;;
    esac ;;
  cloudformation/get-template)
    # The planned template body of a change set; defaults to the bundled example template.
    if [[ -n ${MOCK_PLANNED_TEMPLATE:-} ]]; then printf '%s\n' "$MOCK_PLANNED_TEMPLATE"; elif [[ -f ${MOCK_LOG}.template ]]; then sed 's/$/\r/' "$(cat "${MOCK_LOG}.template")"; else printf '%s\r\n' 'Resources: {}'; fi ;;
  cloudformation/execute-change-set) [[ ${MOCK_EXECUTION_FAILURE:-0} == 0 ]] ;;
  *) echo "Unexpected fake AWS operation: $service/$operation" >&2; exit 99 ;;
esac
