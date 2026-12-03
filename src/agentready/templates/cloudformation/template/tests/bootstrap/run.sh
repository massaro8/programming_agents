#!/usr/bin/env bash
# Offline regression tests of scripts/bootstrap.sh: static preflight before any AWS
# write, configuration/identity checks, and change-set binding at apply time.
# Requires the gate's local tools (cfn-lint, cfn-guard, PyYAML); never calls AWS.
#
# Cost control: the real preflight (cfn-lint + Guard) runs only in the cases that test
# the preflight itself. Guard rule coverage lives in tests/fixtures (scripts/fixture_check.py).
# Cases that test other logic replace scripts/template_checks.py with a stub that records
# each call in the fake AWS log, so the tests still prove that the preflight runs before
# every AWS write and that a failing preflight stops the script.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
infra_root=$(cd -- "$here/../.." && pwd)
repo=$infra_root
[[ $(basename -- "$infra_root") != infrastructure ]] || repo=$(cd -- "$infra_root/.." && pwd)
python=${PYTHON:-python}
# Reuse the repository's own tool discovery so tests see the same cfn-lint/Guard/PyYAML.
tool_info=$(cd -- "$repo" && "$python" "$here/tools.py")
yaml_python=$(sed -n 1p <<<"$tool_info" | tr -d '\r')
[[ -n $yaml_python ]] || { echo 'bootstrap tests need PyYAML (cfn-lint toolchain)' >&2; exit 1; }
tool_path=''
while IFS= read -r directory; do
  directory=${directory%$'\r'}
  command -v cygpath >/dev/null && directory=$(cygpath -u "$directory")
  tool_path+="$directory:"
done < <(sed -n '2,3p' <<<"$tool_info")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/bin"
cp "$here/aws-fake.sh" "$work/bin/aws"
chmod +x "$work/bin/aws"
pass=0 fail=0
arn=arn:aws:cloudformation:eu-west-1:123456789012:changeSet/bootstrap/unique

fresh() { # [stub]
  rm -rf -- "$work/repo"
  mkdir -p "$work/repo"
  cp -R "$repo/scripts" "$work/repo/"
  target=$work/repo
  if [[ $infra_root != "$repo" ]]; then target=$work/repo/infrastructure; mkdir -p "$target"; fi
  mkdir -p "$target/stacks"
  cp -R "$infra_root/policies" "$infra_root/deployment" "$target/"
  cp -R "$infra_root/stacks/bootstrap" "$target/stacks/"
  printf '%s\n' 'sandbox sandbox SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE example' >>"$target/deployment/environments.conf"
  template=$target/stacks/bootstrap/deployment-identities.yaml
  # Projects generated with --bitbucket-workspace already carry a slug: start every case unconfigured.
  sed -i -E 's#(api\.bitbucket\.org/2\.0/workspaces/)[^/]+(/pipelines-config)#\1REPLACE_WITH_WORKSPACE\2#g' "$template"
  if [[ ${1:-} == stub ]]; then
    printf '%s\n' 'import os, sys' \
      'with open(os.environ["MOCK_LOG_NATIVE"], "a", encoding="utf-8") as log:' \
      '    log.write("PREFLIGHT " + " ".join(sys.argv[1:2]) + "\n")' \
      'sys.exit(int(os.environ.get("MOCK_PREFLIGHT_EXIT", "0")))' >"$work/repo/scripts/template_checks.py"
  fi
  : >"$work/log"
  rm -f "$work/log.description" "$work/log.template" "$work/log.parameters"
}
native() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else printf '%s' "$1"; fi; }
configure() { sed -i 's/REPLACE_WITH_WORKSPACE/example-workspace/g' "$template"; }
escalate() { "$yaml_python" "$here/escalate.py" "$template" "$1"; }
run() {
  (cd "$work/repo" && env PATH="$work/bin:$tool_path$PATH" PYTHON="$yaml_python" MOCK_LOG="$work/log"     MOCK_LOG_NATIVE="$(native "$work/log")" \
    SANDBOX_ACCOUNT=123456789012 \
    BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc \
    BOOTSTRAP_OIDC_AUDIENCE='ari:cloud:bitbucket::workspace/33333333-3333-3333-3333-333333333333' BOOTSTRAP_OIDC_SUBJECT='{11111111-1111-1111-1111-111111111111}:{22222222-2222-2222-2222-222222222222}:*' \
    "$@" bash scripts/bootstrap.sh "${args[@]}") >"$work/out" 2>&1
}
expect() { # name expected-exit [VAR=value...]
  local name=$1 want=$2 got=0
  shift 2
  run "$@" || got=$?
  if { ((want == 0)) && ((got == 0)); } || { ((want != 0)) && ((got != 0)); }; then
    pass=$((pass+1))
  else
    fail=$((fail+1)); echo "FAIL $name (exit $got)"; cat "$work/out"
  fi
}
check() { if eval "$2"; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL $1"; cat "$work/out"; fi; }
no_writes() { check "$1: no AWS write" "! grep -Eq 'create-change-set|execute-change-set|update-termination-protection|create-open-id-connect-provider|add-client-id' '$work/log'"; }
no_aws() { check "$1: AWS not contacted" "! grep -Ev '^PREFLIGHT' '$work/log' | grep -q ."; }
# Line number of the first log entry matching a pattern (0 when absent).
at() { grep -n -m1 -E "$1" "$work/log" | cut -d: -f1 || true; }
before() { # name first-pattern later-pattern
  local first later
  first=$(at "$2") later=$(at "$3")
  check "$1" "[[ -n '$first' && -n '$later' ]] && ((first < later))"
}

# --- Real preflight (cfn-lint + Guard + template checks) -------------------------------
fresh; args=(check); expect 'shipped template passes static preflight' 0
fresh; configure; args=(plan sandbox --authorize-plan); expect 'valid plan with real preflight' 0
check 'valid plan output' "grep -q 'changeSet/bootstrap' '$work/out' && grep -q -- '--capabilities CAPABILITY_NAMED_IAM' '$work/log'"
# RT-BOOT-04 / GAP-028: escalation in the bootstrap template is rejected by the real
# preflight before any AWS write, in every mode. Per-rule coverage: tests/fixtures.
fresh; configure; escalate admin-execution-role
args=(plan sandbox --authorize-plan); expect 'plan rejects escalation' 1; no_writes 'plan escalation'
check 'escalation rejected by the static preflight' "grep -q 'Static preflight failed' '$work/out'"
args=(deploy sandbox --authorize-deploy); expect 'deploy rejects escalation' 1; no_writes 'deploy escalation'
args=(check); expect 'check rejects escalation' 1
# GAP-026 shape in the bootstrap: deployment role assumable from any repository.
fresh; escalate wildcard-subject; args=(check); expect 'check rejects wildcard OIDC subject' 1

# --- Stubbed preflight: ordering, configuration and change-set binding -----------------
fresh stub; args=(plan sandbox --authorize-plan); expect 'placeholder blocks planning' 1; no_aws 'placeholder'
fresh stub; configure; args=(plan sandbox); expect 'plan needs the authorization flag' 1; no_aws 'unauthorized plan'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'valid plan' 0
before 'preflight runs before create-change-set' '^PREFLIGHT' 'create-change-set'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'failing preflight stops plan' 1 MOCK_PREFLIGHT_EXIT=1; no_writes 'failing preflight'

fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'unexpected operator account' 1 MOCK_ACCOUNT=210987654321; no_writes 'account'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'provider in another account' 1 BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::210987654321:oidc-provider/oidc.example.org; no_aws 'provider'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'missing OIDC subject' 1 BOOTSTRAP_OIDC_SUBJECT=; no_aws 'subject'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'wildcard subject variable' 1 'BOOTSTRAP_OIDC_SUBJECT=*'; no_aws 'subject variable'
fresh stub; configure; args=(plan unknown --authorize-plan); expect 'unconfigured environment' 1; no_aws 'environment'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'repository-wide subject (any environment or step)' 1 'BOOTSTRAP_OIDC_SUBJECT={11111111-1111-1111-1111-111111111111}:*'; no_aws 'repository-wide subject'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'subject wildcard inside the repository UUID' 1 'BOOTSTRAP_OIDC_SUBJECT={11111111-1111-1111-1111-111111111111}*:{22222222-2222-2222-2222-222222222222}:*'; no_aws 'prefix subject'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'audience of another provider' 1 BOOTSTRAP_OIDC_AUDIENCE=sts.amazonaws.com; no_aws 'audience'
fresh stub; configure; printf '%s\n' 'sandbox-eu sandbox-eu SANDBOX_ACCOUNT eu-west-1 R E example' >>"$target/deployment/environments.conf"; args=(plan sandbox --authorize-plan); expect 'overlapping environment stack prefixes' 1; no_aws 'overlap'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'access denied is not absence' 1 MOCK_DENIED=1; no_writes 'denied'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'unhealthy bootstrap stack' 1 MOCK_STATUS=UPDATE_ROLLBACK_FAILED; no_writes 'unhealthy'

# Setup planning (read only) and idempotent provider creation (RT-OIDC-STATUS/PROVIDER).
fresh stub; configure; args=(provider sandbox --authorize-create); expect 'missing provider: create' 0 MOCK_PROVIDERS=''
check 'missing provider is created once' "[[ \$(grep -c create-open-id-connect-provider '$work/log') == 1 ]]"
fresh stub; configure; args=(provider sandbox --authorize-create); expect 'existing provider reused' 0 'MOCK_PROVIDERS=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc' 'MOCK_CLIENT_IDS=ari:cloud:bitbucket::workspace/33333333-3333-3333-3333-333333333333'; no_writes 'existing provider'
fresh stub; configure; args=(provider sandbox --authorize-create); expect 'existing provider without this audience is not modified' 1 'MOCK_PROVIDERS=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc' MOCK_CLIENT_IDS=sts.amazonaws.com; no_writes 'foreign audience'
fresh stub; args=(provider sandbox --authorize-create); expect 'provider needs the workspace' 1; no_writes 'placeholder provider'
fresh stub; configure; args=(provider sandbox --authorize-create); expect 'provider in an unexpected account' 1 MOCK_ACCOUNT=210987654321; no_writes 'provider account'
fresh stub; configure; args=(status sandbox); expect 'status on an empty account' 0 MOCK_PROVIDERS=''; no_writes 'status empty'
check 'status proposes provider creation' "grep -q 'CREATE.*provider sandbox --authorize-create' '$work/out'"
check 'status proposes the bootstrap plan' "grep -q 'CREATE.*plan sandbox --authorize-plan' '$work/out'"
fresh stub; configure; args=(status sandbox); expect 'status on a configured account' 0 'MOCK_PROVIDERS=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc' MOCK_STATUS=UPDATE_COMPLETE; no_writes 'status configured'
check 'status reuses the existing provider' "grep -q 'OK.*provider exists' '$work/out'"
check 'status reports account Block Public Access' "grep -q 'OK.*Block Public Access' '$work/out'"
check 'status never proposes recreating existing parts' "! grep -Eq 'CREATE' '$work/out'"
fresh stub; configure; printf '%s\n' 'main prod PROD_ACCOUNT eu-west-1 PROD_DEPLOYMENT_ROLE PROD_EXECUTION_ROLE example' >>"$target/deployment/environments.conf"
args=(status sandbox); expect 'status with several environments' 0 MOCK_PROVIDERS=''; no_writes 'status several environments'
check 'status names the selected environment variables' "grep -q 'SANDBOX_DEPLOYMENT_ROLE' '$work/out' && ! grep -q PROD_ '$work/out'"
fresh stub; args=(status sandbox); expect 'status reports the workspace placeholder' 0; no_writes 'status placeholder'
check 'status names the placeholder' "grep -q 'MANUAL.*REPLACE_WITH_WORKSPACE' '$work/out'"
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'provider ARN of another issuer' 1 BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com; no_aws 'issuer mismatch'

# Apply re-checks the plan: label, stored template and parameters, preflight, no destructive change.
fresh stub; configure; args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'change set from another plan rejected' 1 MOCK_DESCRIPTION='repository-bootstrap sha256=0'; no_writes 'fingerprint'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'plan before forged change sets' 0
: >"$work/log"
printf 'Resources: {}\n' >"$work/other.yaml"
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'matching label but different planned template' 1 MOCK_TEMPLATE_BODY="$work/other.yaml"; no_writes 'forged template'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'matching label but different planned parameters' 1 'MOCK_PLANNED_PARAMETERS=EnvironmentName\tsandbox\nNamespace\texample\nOidcAudience\tari:cloud:bitbucket::workspace/44444444-4444-4444-4444-444444444444\nOidcProviderArn\tarn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc\nOidcSubject\t{11111111-1111-1111-1111-111111111111}:{22222222-2222-2222-2222-222222222222}:*\nWorkloadServicePrincipals\tec2.amazonaws.com'; no_writes 'forged parameters'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'parameters changed after plan' 1 'BOOTSTRAP_OIDC_AUDIENCE=ari:cloud:bitbucket::workspace/44444444-4444-4444-4444-444444444444'; no_writes 'parameters changed'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'failing preflight stops apply' 1 MOCK_PREFLIGHT_EXIT=1; no_writes 'apply preflight'
escalate changed-output
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'template changed after plan' 1; no_writes 'template changed'
fresh stub; configure; args=(plan sandbox --authorize-plan); expect 'plan before apply checks' 0
: >"$work/log"
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'remove refused' 1 'MOCK_CHANGES=Remove\tDeploymentRole\tAWS::IAM::Role\tNone'; no_writes 'remove'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'replacement refused' 1 'MOCK_CHANGES=Modify\tExecutionRole\tAWS::IAM::Role\tTrue'; no_writes 'replacement'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'nested or non-resource change refused' 1 MOCK_UNSUPPORTED=1; no_writes 'unsupported'
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'other stack refused' 1 MOCK_STACK=example-sandbox-network; no_writes 'stack'
args=(apply sandbox "$arn" --authorize-execution other); expect 'apply needs the same ARN twice' 1; no_writes 'arn'
: >"$work/log"
args=(apply sandbox "$arn" --authorize-execution "$arn"); expect 'valid apply' 0 MOCK_STATUS=CREATE_COMPLETE
before 'apply preflight runs before execute-change-set' '^PREFLIGHT' 'execute-change-set'
check 'apply executes and enables termination protection' "grep -q 'execute-change-set' '$work/log' && grep -q 'update-termination-protection' '$work/log'"

echo "Bootstrap tests: $pass passed, $fail failed"
((fail == 0))
