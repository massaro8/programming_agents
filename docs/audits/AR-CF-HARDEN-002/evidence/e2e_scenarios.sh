#!/usr/bin/env bash
# AR-CF-HARDEN-002 Phase 10: generate projects with the CLI and verify scenarios A-H offline.
# No AWS: every `aws` call resolves to the bundled bootstrap simulator placed first on PATH.
# Usage: e2e_scenarios.sh <scratch-dir> <cfn-guard executable>
set -uo pipefail
S=$1 GUARD=$2
AR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../.." && pwd)
OUT=$S/e2e
rm -rf "$OUT"; mkdir -p "$OUT/fakebin"
REPORT=$OUT/report.txt
log() { printf '%s\n' "$*" | tee -a "$REPORT"; }
result() { if [[ $2 == 0 ]]; then log "PASS $1"; else log "FAIL $1 (exit $2)"; fi; }
cp "$AR/src/agentready/templates/cloudformation/template/tests/bootstrap/aws-fake.sh" "$OUT/fakebin/aws"
chmod +x "$OUT/fakebin/aws"
export MOCK_LOG=$OUT/aws.log
gen() { # name args...
  local name=$1; shift
  (cd "$AR" && uv run agentready init "$OUT/$name" "$@") >"$OUT/$name-init.log" 2>&1
  local code=$?
  mkdir -p "$OUT/$name/.tools/bin" && cp "$GUARD" "$OUT/$name/.tools/bin/"
  (cd "$OUT/$name" && git init -q && git add -A && git -c user.email=t@example.org -c user.name=t commit -qm init) >/dev/null 2>&1
  return $code
}
check() { (cd "$OUT/$1" && "${2:-python}" scripts/project.py check) >"$OUT/$1-check.log" 2>&1; }
doctor() { (cd "$AR" && uv run agentready doctor "$OUT/$1") >"$OUT/$1-doctor.log" 2>&1; }

log "== A: CloudFormation without CI"
gen a-none --family cloudformation --ci none; result "A init" $?
[[ ! -e $OUT/a-none/bitbucket-pipelines.yml && ! -e $OUT/a-none/.github && ! -e $OUT/a-none/docs/infrastructure/OIDC_BITBUCKET.md ]]; result "A no CI files or provider guide" $?
check a-none; result "A project.py check" $?
doctor a-none; result "A doctor healthy" $?
grep -q "CI provider: None" "$OUT/a-none-init.log"; result "A first-run summary states no CI" $?

log "== B: CloudFormation with Bitbucket, workspace, region, environments"
gen b-bitbucket --family cloudformation --ci bitbucket --bitbucket-workspace example-workspace --aws-region eu-west-1 --environments dev,cert; result "B init" $?
! grep -q REPLACE_WITH_WORKSPACE "$OUT/b-bitbucket/stacks/bootstrap/deployment-identities.yaml"; result "B workspace placeholder filled" $?
[[ -f $OUT/b-bitbucket/docs/infrastructure/OIDC_BITBUCKET.md && -f $OUT/b-bitbucket/docs/START_HERE.md && ! -e $OUT/b-bitbucket/.github ]]; result "B Bitbucket guide present, GitHub workflow absent" $?
grep -q '^dev dev DEV_ACCOUNT eu-west-1 DEV_DEPLOYMENT_ROLE DEV_EXECUTION_ROLE' "$OUT/b-bitbucket/deployment/environments.conf"; result "B environments.conf rows" $?
check b-bitbucket; result "B project.py check (lint, Guard, fixtures, engine, bootstrap, pipeline, references)" $?
[[ -s $OUT/b-bitbucket/.validation/deploy-receipt.sha256 ]]; result "B validation receipt written" $?
doctor b-bitbucket; result "B doctor healthy" $?
grep -q "Next steps" "$OUT/b-bitbucket-init.log"; result "B next steps printed" $?

log "== C: multiple environments with custom branches"
gen c-multi --family cloudformation --ci bitbucket --bitbucket-workspace example-workspace --aws-region eu-central-1 --environments dev=develop,stage=release/stage,prod=main; result "C init" $?
(cd "$OUT/c-multi" && python scripts/pipeline_check.py) >"$OUT/c-pipeline.log" 2>&1; result "C pipeline_check" $?
grep -q 'trigger: manual' "$OUT/c-multi/bitbucket-pipelines.yml" && grep -q 'test-prod-oidc' "$OUT/c-multi/bitbucket-pipelines.yml"; result "C later environments manual, per-env OIDC test pipelines" $?
grep -q '^release/stage stage STAGE_ACCOUNT eu-central-1' "$OUT/c-multi/deployment/environments.conf"; result "C branch mapping" $?
gen c-overlap --family cloudformation --environments prod,prod-dr --aws-region eu-west-1; [[ $? != 0 && ! -e $OUT/c-overlap/AGENTS.md ]]; result "C overlapping environment prefixes refused at init, nothing written" $?
doctor c-multi; result "C doctor healthy" $?

log "== D/E: existing AWS configuration and invalid OIDC (bootstrap.sh against the simulator)"
B=$OUT/b-bitbucket
run_boot() { (cd "$B" && env PATH="$OUT/fakebin:$PATH" DEV_ACCOUNT=123456789012 \
  BOOTSTRAP_OIDC_AUDIENCE='ari:cloud:bitbucket::workspace/{33333333-3333-3333-3333-333333333333}' \
  BOOTSTRAP_OIDC_SUBJECT='{11111111-1111-1111-1111-111111111111}:{22222222-2222-2222-2222-222222222222}:*' \
  BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc \
  "$@") >"$OUT/boot.log" 2>&1; }
provider=arn:aws:iam::123456789012:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc
: >"$MOCK_LOG"; run_boot env MOCK_PROVIDERS="$provider" MOCK_STATUS=UPDATE_COMPLETE bash scripts/bootstrap.sh status dev
code=$?; ! grep -q CREATE "$OUT/boot.log" && [[ $code == 0 ]]; result "D status on existing provider and stack proposes no creation" $?
: >"$MOCK_LOG"; run_boot env MOCK_PROVIDERS="$provider" MOCK_CLIENT_IDS='ari:cloud:bitbucket::workspace/{33333333-3333-3333-3333-333333333333}' bash scripts/bootstrap.sh provider dev --authorize-create
code=$?; ! grep -q create-open-id-connect-provider "$MOCK_LOG" && [[ $code == 0 ]]; result "D existing provider reused, not duplicated" $?
: >"$MOCK_LOG"; run_boot env MOCK_PROVIDERS="$provider" MOCK_CLIENT_IDS=sts.amazonaws.com bash scripts/bootstrap.sh provider dev --authorize-create
code=$?; ! grep -q -E 'create-open-id-connect-provider|add-client-id' "$MOCK_LOG" && [[ $code != 0 ]]; result "D provider with foreign audience not modified" $?
for case in "issuer:BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" \
            "audience:BOOTSTRAP_OIDC_AUDIENCE=sts.amazonaws.com" \
            "repository-wide:BOOTSTRAP_OIDC_SUBJECT={11111111-1111-1111-1111-111111111111}:*" \
            "any-subject:BOOTSTRAP_OIDC_SUBJECT=*" \
            "foreign-account-provider:BOOTSTRAP_OIDC_PROVIDER_ARN=arn:aws:iam::210987654321:oidc-provider/api.bitbucket.org/2.0/workspaces/example-workspace/pipelines-config/identity/oidc"; do
  : >"$MOCK_LOG"; run_boot env "${case#*:}" bash scripts/bootstrap.sh plan dev --authorize-plan
  code=$?; ! grep -q create-change-set "$MOCK_LOG" && [[ $code != 0 ]]; result "E invalid OIDC refused before any change set: ${case%%:*}" $?
done

log "== F: direct deployment entrypoint"
(cd "$B" && bash scripts/deploy.sh plan dev artifact-storage --authorize-plan) >"$OUT/f1.log" 2>&1
[[ $? != 0 ]] && ! grep -qi 'receipt' "$OUT/f1.log"; result "F current receipt accepted; later configuration checks still stop the direct run" $?
printf '%s\n' '# edited after validation' >>"$B/stacks/storage/artifacts.yaml"
(cd "$B" && bash scripts/deploy.sh plan dev artifact-storage --authorize-plan) >"$OUT/f2.log" 2>&1
[[ $? != 0 ]] && grep -q 'changed after validation' "$OUT/f2.log"; result "F template edited after validation refused" $?
(cd "$B" && git checkout -q -- stacks/storage/artifacts.yaml && rm -rf .validation && bash scripts/deploy.sh plan dev artifact-storage --authorize-plan) >"$OUT/f3.log" 2>&1
[[ $? != 0 ]] && grep -q 'Missing validation receipt' "$OUT/f3.log"; result "F missing receipt refused" $?
(cd "$B" && CFN_SKIP_VALIDATION=1 SKIP_RECEIPT=1 bash scripts/deploy.sh plan dev artifact-storage --authorize-plan) >"$OUT/f4.log" 2>&1
[[ $? != 0 ]] && grep -q 'Missing validation receipt' "$OUT/f4.log"; result "F no environment-variable bypass" $?

log "== G: detach"
(cd "$AR" && uv run agentready detach "$B") >"$OUT/g-detach.log" 2>&1; result "G detach" $?
[[ ! -e $B/.agentready ]]; result "G metadata removed" $?
(cd "$B" && env -u VIRTUAL_ENV PYTHONPATH= python -c 'import agentready' ) >/dev/null 2>&1; [[ $? != 0 ]]; result "G agentready not importable from project" $?
(cd "$B" && git add -A >/dev/null 2>&1; env -u VIRTUAL_ENV python scripts/project.py check) >"$OUT/g-check.log" 2>&1; result "G project.py check after detach" $?

log "== H: other profiles (Hybrid; Python covered by the pytest suite)"
gen h-hybrid --family python --with cloudformation --ci none; result "H Hybrid init with --ci none" $?
doctor h-hybrid; result "H Hybrid doctor healthy" $?
[[ -f $OUT/h-hybrid/.github/workflows/ci.yml && ! -e $OUT/h-hybrid/bitbucket-pipelines.yml ]]; result "H Hybrid keeps Python CI, no Bitbucket files" $?
(cd "$AR" && uv run agentready init "$OUT/h-python" --family python --ci none) >"$OUT/h-python.log" 2>&1; [[ $? != 0 ]]; result "H Python family rejects CloudFormation-only options" $?
log "== done"
grep -c '^FAIL' "$REPORT" | sed 's/^/failures: /' | tee -a "$REPORT"
