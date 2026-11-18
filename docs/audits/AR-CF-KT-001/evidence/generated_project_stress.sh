#!/usr/bin/env bash
# AR-CF-KT-001 Phase 11: generate a CloudFormation project with the CLI, validate it,
# inject adversarial errors one at a time into fresh copies, then detach and re-check.
# Offline only. Usage: stress.sh <scratch-dir> <cfn-guard.exe>
set -uo pipefail
S=$1 GUARD=$2
AR=/c/z_personale/programming_agents
OUT=$S/stress
rm -rf "$OUT"; mkdir -p "$OUT"
log() { printf '%s\n' "$*" | tee -a "$OUT/report.txt"; }
cd "$AR"
log "== generate"
uv run agentready init "$OUT/base" --family cloudformation >"$OUT/init.log" 2>&1; log "init exit=$?"
mkdir -p "$OUT/base/.tools/bin" && cp "$GUARD" "$OUT/base/.tools/bin/"
( cd "$OUT/base" && git init -q 2>/dev/null; git add -A >/dev/null 2>&1; git -c user.email=t@example.org -c user.name=t commit -qm init >/dev/null 2>&1 )
log "== baseline check"
( cd "$OUT/base" && python scripts/project.py check ) >"$OUT/base-check.log" 2>&1; log "baseline check exit=$?"
uv run agentready doctor "$OUT/base" >"$OUT/base-doctor.log" 2>&1; log "baseline doctor exit=$?"

case_copy() { rm -rf "$OUT/case"; cp -R "$OUT/base" "$OUT/case"; }
run_check() { ( cd "$OUT/case" && python scripts/project.py sync >/dev/null 2>&1; python scripts/project.py check ) >"$OUT/$1.log" 2>&1; echo $?; }
expect_fail() { # name stage-pattern
  local code; code=$(run_check "$1")
  if [[ $code != 0 ]] && grep -Eq "$2" "$OUT/$1.log"; then log "PASS $1 (check exit $code, matched '$2')"
  else log "FAIL $1 (check exit $code; pattern '$2' $(grep -Ec "$2" "$OUT/$1.log") hits)"; fi
}
log "== adversarial"
# 1 IAM role with arbitrary logical ID and admin rights in a catalog stack.
case_copy; mkdir -p "$OUT/case/stacks/compute"
cat >"$OUT/case/stacks/compute/helper.yaml" <<'YAML'
AWSTemplateFormatVersion: '2010-09-09'
Resources:
  TotallyHarmlessHelper:
    Type: AWS::IAM::Role
    Properties:
      Path: /x/workload/
      PermissionsBoundary: !Sub 'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/x/boundary'
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement: [{Effect: Allow, Principal: {Service: ec2.amazonaws.com}, Action: sts:AssumeRole}]
      Policies:
        - PolicyName: p
          PolicyDocument: {Version: '2012-10-17', Statement: [{Effect: Allow, Action: '*', Resource: '*'}]}
YAML
expect_fail iam-arbitrary-logical-id 'iam_inline_policies_least_privilege|IAM-01'
# 2 Unauthorized trust on a bounded workload role (GAP-026).
case_copy; mkdir -p "$OUT/case/stacks/compute"
cat >"$OUT/case/stacks/compute/partner.yaml" <<'YAML'
AWSTemplateFormatVersion: '2010-09-09'
Parameters:
  Partner: {Type: String}
Resources:
  PartnerAccess:
    Type: AWS::IAM::Role
    Properties:
      Path: /x/workload/
      PermissionsBoundary: !Sub 'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/x/boundary'
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement: [{Effect: Allow, Principal: {AWS: !Ref Partner}, Action: sts:AssumeRole}]
YAML
expect_fail workload-untrusted-principal 'iam_role_trust_restricted|IAM-05'
# 3 Pipeline: manual first step on a branch pipeline.
case_copy; python - "$OUT/case/bitbucket-pipelines.yml" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s = s.replace("    dev:\n", "    dev:\n      - step:\n          name: Approve\n          trigger: manual\n          script: [echo approve]\n", 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
PY
expect_fail pipeline-manual-first-step 'CI-01'
# 4 Pipeline: deployment without prior validation.
case_copy; python - "$OUT/case/scripts/pipeline_check.py" "$OUT/case/bitbucket-pipelines.yml" <<'PY'
import re, sys
p = sys.argv[2]; s = open(p, encoding="utf-8").read()
s2 = re.sub(r"(    dev:\n)      - step: \*validate\n", r"\1", s, count=1)
open(p, "w", encoding="utf-8", newline="\n").write(s2)
print("changed" if s2 != s else "UNCHANGED")
PY
expect_fail pipeline-deploy-without-validation 'CI-06'
# 5 Documentation reference to a removed directory.
case_copy; printf '\nEnvironment inputs live in `parameters/sandbox.json`.\n' >>"$OUT/case/AGENTS.md"
expect_fail doc-missing-path 'parameters/'
uv run agentready doctor "$OUT/case" >"$OUT/doc-doctor.log" 2>&1 && log "FAIL doctor accepted broken reference" || log "PASS doctor rejects broken reference"
# 6 Dangerous bootstrap change (GAP-028).
case_copy; python - "$OUT/case/stacks/bootstrap/deployment-identities.yaml" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s = s.replace("                  - cloudformation:DeleteChangeSet\n", "                  - cloudformation:DeleteChangeSet\n                  - iam:PutRolePolicy\n", 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
PY
expect_fail bootstrap-escalation 'bootstrap_deployment_role_scope|BST-02'
( cd "$OUT/case" && bash scripts/bootstrap.sh check ) >"$OUT/bootstrap-check.log" 2>&1 && log "FAIL bootstrap.sh check accepted escalation" || log "PASS bootstrap.sh check rejects escalation"
# 7 Bootstrap template enrolled in the catalog.
case_copy; sed -i 's#^03-storage#00-bootstrap identities stacks/bootstrap/deployment-identities.yaml - manual\n03-storage#' "$OUT/case/stacks/catalog.conf"
expect_fail catalog-bootstrap-row 'Bootstrap templates are deployed only by scripts/bootstrap.sh'
# 8 Real-looking identifier in docs.
case_copy; printf '\nRole: arn:aws:iam::428817301956:role/x\n' >>"$OUT/case/docs/ARCHITECTURE.md"
( cd "$OUT/case" && git add -A >/dev/null 2>&1 )
expect_fail identifier-in-docs 'aws-account-id'
grep -q 428817301956 "$OUT/identifier-in-docs.log" && log "FAIL identifier value printed" || log "PASS identifier value not printed"
# 9 Export added to a stack.
case_copy; printf '    Export:\n      Name: leaked\n' >>"$OUT/case/stacks/storage/artifacts.yaml"
expect_fail stack-export 'TPL-01'

# 10 IAM bootstrap invoked from a pipeline step.
case_copy; python - "$OUT/case/bitbucket-pipelines.yml" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s = s.replace("  custom:\n", "  custom:\n    bootstrap-dev:\n      - step: *validate\n      - step:\n          oidc: true\n          deployment: dev\n          script:\n            - '[ \"$BITBUCKET_BRANCH\" = dev ] || exit 1'\n            - cd scripts && ./bootstrap.sh deploy dev --authorize-deploy\n", 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
PY
expect_fail pipeline-runs-bootstrap 'CI-07'

# Engine scenarios: the generated project's own deploy.sh and fake AWS CLI, no AWS.
engine_env() {
  export PATH="$OUT/fakebin:$PATH" MOCK_LOG="$OUT/engine-aws.log"
  export BITBUCKET_BRANCH=sandbox BITBUCKET_DEPLOYMENT_ENVIRONMENT=sandbox AWS_REGION=eu-west-1
  export BITBUCKET_STEP_OIDC_TOKEN=synthetic-offline-token SANDBOX_ACCOUNT=123456789012
  export SANDBOX_DEPLOYMENT_ROLE=arn:aws:iam::123456789012:role/deploy SANDBOX_EXECUTION_ROLE=arn:aws:iam::123456789012:role/execute
  export MOCK_QUERY_HELPER="$(cygpath -m "$OUT/case/tests/engine/changeset_query.py")"
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE AWS_DEFAULT_PROFILE AWS_DEFAULT_REGION
}
engine_case() {
  case_copy
  mkdir -p "$OUT/fakebin" "$OUT/case/stacks/compute"
  cp "$OUT/case/tests/engine/aws-fake.sh" "$OUT/fakebin/aws"; chmod +x "$OUT/fakebin/aws"
  printf '%s\n' 'sandbox sandbox SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE project' >>"$OUT/case/deployment/environments.conf"
  sed -i 's#stacks/storage/artifacts.yaml - auto#stacks/storage/artifacts.yaml sandbox auto#' "$OUT/case/stacks/catalog.conf"
  : >"$OUT/engine-aws.log"
}
# 11 Parameter of a later stack not resolvable: nothing may be changed.
engine_case
printf '%s\n' "AWSTemplateFormatVersion: '2010-09-09'" 'Parameters:' '  ArtifactBucketName: {Type: String}' 'Resources:' '  Topic: {Type: AWS::SNS::Topic}' >"$OUT/case/stacks/compute/consumer.yaml"
printf 'ArtifactBucketName\tNone\tFalse\n' >"$OUT/case/stacks/compute/consumer.yaml.params"
printf '%s\n' '04-compute consumer stacks/compute/consumer.yaml sandbox auto' >>"$OUT/case/stacks/catalog.conf"
( cd "$OUT/case" && engine_env && MOCK_MISSING=1 bash scripts/deploy.sh ) >"$OUT/engine-missing.log" 2>&1; code=$?
if [[ $code != 0 ]] && grep -q ArtifactBucketName "$OUT/engine-missing.log" && ! grep -q create-change-set "$OUT/engine-aws.log"; then
  log "PASS engine-missing-parameter (exit $code, no create-change-set)"
else log "FAIL engine-missing-parameter (exit $code)"; fi
# 12 Forbidden change set (Remove) from a realistic describe-change-set response.
engine_case
( cd "$OUT/case" && engine_env && MOCK_CHANGESET_JSON="$OUT/case/tests/engine/changesets/remove.json" bash scripts/deploy.sh ) >"$OUT/engine-remove.log" 2>&1; code=$?
if [[ $code != 0 ]] && grep -q create-change-set "$OUT/engine-aws.log" && ! grep -q execute-change-set "$OUT/engine-aws.log" && grep -q "Deletion/import" "$OUT/engine-remove.log"; then
  log "PASS engine-forbidden-change-set (exit $code, planned but never executed)"
else log "FAIL engine-forbidden-change-set (exit $code)"; fi
# 13 Replacement in a realistic change set, reviewed execute path.
engine_case
arn=arn:aws:cloudformation:eu-west-1:123456789012:changeSet/review/unique
( cd "$OUT/case" && engine_env && MOCK_CHANGESET_JSON="$OUT/case/tests/engine/changesets/modify-replacement-true.json" bash scripts/deploy.sh execute sandbox "$arn" --authorize-execution "$arn" ) >"$OUT/engine-replace.log" 2>&1; code=$?
if [[ $code != 0 ]] && ! grep -q execute-change-set "$OUT/engine-aws.log" && grep -q "Replacement risk" "$OUT/engine-replace.log"; then
  log "PASS engine-replacement-refused (exit $code)"
else log "FAIL engine-replacement-refused (exit $code)"; fi

log "== detach"
rm -rf "$OUT/detached"; cp -R "$OUT/base" "$OUT/detached"
uv run agentready detach "$OUT/detached" >"$OUT/detach.log" 2>&1; log "detach exit=$?"
[[ ! -e $OUT/detached/.agentready ]] && log "PASS .agentready removed" || log "FAIL .agentready still present"
# Run without the AgentReady environment: system Python, no PYTHONPATH, uv not used.
( cd "$OUT/detached" && env -u PYTHONPATH -u VIRTUAL_ENV python -c "import importlib.util,sys; sys.exit(importlib.util.find_spec('agentready') is not None)" ) && log "PASS agentready not importable in detached run" || log "WARN agentready importable from system python"
( cd "$OUT/detached" && env -u PYTHONPATH -u VIRTUAL_ENV python scripts/project.py check ) >"$OUT/detached-check.log" 2>&1; log "detached check exit=$?"
grep -rIl "agentready" "$OUT/detached/scripts" "$OUT/detached/tests" | grep -v "\.pyc" | tee "$OUT/detached-refs.txt" | head -5
grep -rIlE "^(from|import) agentready" "$OUT/detached" --include=*.py && log "FAIL detached code imports agentready" || log "PASS no agentready imports"
log "== done"
