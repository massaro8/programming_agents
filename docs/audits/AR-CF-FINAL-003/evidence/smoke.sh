#!/usr/bin/env bash
# AR-CF-FINAL-003 generated-project smoke and negative tests (offline; no AWS).
# Usage: smoke.sh <scratch-dir> <cfn-guard executable>
# One Bitbucket project is generated with the CLI and validated end to end (`project.py check` writes
# the deploy receipt). Negative cases run the specific checker on a disposable copy, so each error is
# shown to be caught for the declared reason without repeating the full check.
set -uo pipefail
S=$1 GUARD=$2
AR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../.." && pwd)
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
OUT=$S/smoke
rm -rf "${OUT:?}"; mkdir -p "$OUT"
REPORT=$OUT/report.txt
P=$OUT/bb
log() { printf '%s\n' "$*" | tee -a "$REPORT"; }
result() { if [[ $2 == 0 ]]; then log "PASS $1"; else log "FAIL $1 (exit $2)"; fi; }
check() { local label=$1; shift; "$@"; result "$label" $?; }
copy() { rm -rf "${OUT:?}/$1"; cp -r "$P" "$OUT/$1"; }
mutate() { python "$HERE/smoke_mutate.py" "$@"; }
expect_fail() { # label pattern command...
  local label=$1 pattern=$2 file
  file="$OUT/$(printf '%s' "$label" | tr -c 'A-Za-z0-9' '_' | cut -c1-40).log"
  shift 2
  "$@" >"$file" 2>&1
  local code=$?
  if [[ $code != 0 ]] && grep -q -- "$pattern" "$file"; then result "$label" 0; else result "$label" 1; fi
}

log "== init (CloudFormation + Bitbucket, workspace, region, two environments)"
(cd "$AR" && uv run agentready init "$P" --family cloudformation --ci bitbucket --bitbucket-workspace example-workspace --aws-region eu-west-1 --environments dev,cert) >"$OUT/init.log" 2>&1
result "init" $?
mkdir -p "$P/.tools/bin" && cp "$GUARD" "$P/.tools/bin/"
(cd "$P" && git init -q && git add -A && git -c user.email=t@example.org -c user.name=t commit -qm init) >/dev/null 2>&1
check "first-run summary points to START_HERE" grep -q "START_HERE" "$OUT/init.log"
check "structure: Bitbucket files present, no GitHub workflow" test -f "$P/bitbucket-pipelines.yml" -a -f "$P/docs/infrastructure/OIDC_BITBUCKET.md" -a ! -e "$P/.github"
check "OIDC issuer filled from --bitbucket-workspace" bash -c "! grep -q REPLACE_WITH_WORKSPACE '$P/stacks/bootstrap/deployment-identities.yaml'"
check "deploy image pinned by digest" grep -Eq '^image: .+@sha256:[0-9a-f]{64}$' "$P/bitbucket-pipelines.yml"
(cd "$AR" && uv run agentready doctor "$P") >"$OUT/doctor.log" 2>&1; result "doctor healthy" $?

log "== full local validation (project.py check: lint, Guard, fixtures, engine, bootstrap, pipeline, references, receipt)"
start=$SECONDS
(cd "$P" && python scripts/project.py check) >"$OUT/check.log" 2>&1; code=$?
log "  project.py check took $((SECONDS - start)) s"
result "project.py check" $code
check "validation receipt written" test -s "$P/.validation/deploy-receipt.sha256"

log "== negative cases (each on a disposable copy, specific checker)"
copy n1
mutate rogue-role "$OUT/n1/stacks/storage/rogue-role.yaml"
expect_fail "unauthorised IAM role (no boundary) rejected by Guard" "workload_role_boundary" \
  bash -c "cd '$OUT/n1' && .tools/bin/cfn-guard validate --rules policies/workload.guard --data stacks/storage/rogue-role.yaml --show-summary fail"

copy n2
check "n2 mutation: OIDC subject pattern ^.*\$" mutate open-subject "$OUT/n2/stacks/bootstrap/deployment-identities.yaml"
expect_fail "over-permissive OIDC subject rejected (TPL-04)" "TPL-04" bash -c "cd '$OUT/n2' && python scripts/template_checks.py"

copy n3
check "n3 mutation: receipt artifact removed" mutate drop-artifacts "$OUT/n3/bitbucket-pipelines.yml"
expect_fail "pipeline without receipt artifact rejected (CI-08)" "CI-08" bash -c "cd '$OUT/n3' && python scripts/pipeline_check.py"

copy n4
check "n4 mutation: deploy image digest removed" mutate drop-digest "$OUT/n4/bitbucket-pipelines.yml"
expect_fail "deploy image without digest rejected (CI-03)" "CI-03" bash -c "cd '$OUT/n4' && python scripts/pipeline_check.py"

copy n5
printf '\nSee [the missing guide](infrastructure/NOT_THERE.md).\n' >>"$OUT/n5/docs/START_HERE.md"
expect_fail "broken documentation reference rejected" "NOT_THERE" bash -c "cd '$OUT/n5' && python scripts/reference_check.py"

copy n6
printf '\n# edited after validation\n' >>"$OUT/n6/stacks/storage/artifacts.yaml"
expect_fail "direct deploy after an edit refused (receipt mismatch), nothing sent to AWS" "receipt mismatch" \
  bash -c "cd '$OUT/n6' && bash scripts/deploy.sh plan dev artifact-storage --authorize-plan"

copy n7
printf '%s\n' '04-storage stack-x stacks/storage/missing.yaml dev' >>"$OUT/n7/stacks/catalog.conf"
expect_fail "catalog entry with a missing template rejected" "missing.yaml" bash -c "cd '$OUT/n7' && bash scripts/deploy.sh catalog"

log "== detach"
copy d1
(cd "$AR" && uv run agentready detach "$OUT/d1") >"$OUT/detach.log" 2>&1; result "detach" $?
check "detach keeps scripts, pipeline and instructions; removes .agentready" test ! -e "$OUT/d1/.agentready" -a -f "$OUT/d1/scripts/deploy.sh" -a -f "$OUT/d1/bitbucket-pipelines.yml" -a -f "$OUT/d1/AGENTS.md"
(cd "$OUT/d1" && python scripts/pipeline_check.py && python scripts/reference_check.py && python scripts/template_checks.py) >"$OUT/detached-checks.log" 2>&1
result "detached project: pipeline, reference and template checks pass" $?

log "== done"
grep -c '^FAIL' "$REPORT" | sed 's/^/failures: /' | tee -a "$REPORT"
