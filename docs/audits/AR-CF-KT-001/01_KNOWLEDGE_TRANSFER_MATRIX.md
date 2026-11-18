# AR-CF-KT-001 — 01 · Knowledge transfer matrix

Source: `CF-AUDIT-001/06_AGENTREADY_INTEGRATION_BLUEPRINT.md` (28 proposals: 8 P0, 12 P1, 8 P2),
reconciled with `03_RULE_REGISTRY.yaml` (77 unique rule IDs, verified), `05_GAPS_AND_RISKS.md`,
`07_REGRESSION_TEST_BLUEPRINT.md`, the corrections in `09_INDEPENDENT_REVIEW.md`, the AgentReady
working tree (baseline `bcb5acb` plus pre-existing uncommitted W008/W009 work) and the ASIA
reference at `origin/dev` (`2b4ed57`, 18 commits ahead of the audited `514fabd`; read with
`git show`, working tree untouched).

Legend. **State** = AgentReady state before this intervention (ALREADY IMPLEMENTED, PARTIALLY
IMPLEMENTED, MISSING, INCORRECT, OBSOLETE, CONFLICTED, NOT APPLICABLE). **Level** = generalization
(CORE, PROFILE = AWS/CloudFormation, CI = CI provider, PROJECT). **Target** = CORE, PROFILE,
TEMPLATE, STANDARD, SKILL, DOCTOR, VALIDATION, TEST, DOCUMENTATION. **Outcome** = final status
(IMPLEMENTED, ALREADY_PRESENT, PARTIALLY_IMPLEMENTED, DEFERRED, NOT_APPLICABLE, BLOCKED); the
evidence for every outcome is in `05_REGRESSION_RESULTS.md`.

## Summary

| Proposal | Prio | Source rules / lessons / gaps | State before | Level | Target | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| AR-P0-01 Reference doctor | P0 | CF-RULE-100, LL-17, GAP-005 | PARTIALLY (doctor checks links in AGENTS.md/CLAUDE.md only) | CORE | DOCTOR, VALIDATION | IMPLEMENTED |
| AR-P0-02 Real structure in profile standards | P0 | CF-RULE-002, 080…083, LL-03 | INCORRECT (`parameters/` in 3 standards + README, `standards/python.md` link) | PROFILE | STANDARD, TEMPLATE | IMPLEMENTED |
| AR-P0-03 Guard IAM by type | P0 | CF-RULE-066, GAP-001 | MISSING (no IAM rule at all) | PROFILE | VALIDATION, TEST | IMPLEMENTED |
| AR-P0-04 Bitbucket pipeline correct by construction + lint | P0 | CF-RULE-048, GAP-002 | PARTIALLY (cert already starts with an automatic step; no lint) | CI | TEMPLATE, VALIDATION | IMPLEMENTED |
| AR-P0-05 Subcommand smoke test + family isolation | P0 | GAP-012, LL-17 | INCORRECT (CFN docs link `python.md`, `uv.lock`; shared `context.py` prints `uv run`) | CORE | TEST, TEMPLATE | IMPLEMENTED |
| AR-P0-06 Destructive gate tested on real JSON | P0 | CF-RULE-030, 097, GAP-007 | PARTIALLY (gate implemented, tests feed pre-projected rows) | PROFILE | TEST | IMPLEMENTED |
| AR-P0-07 Identifier / secret scanner | P0 | CF-RULE-084, LL-16, GAP-013 | MISSING | CORE | VALIDATION | IMPLEMENTED |
| AR-P0-08 Workload trust rule + static bootstrap check | P0 | CF-RULE-067, GAP-026, GAP-028 | MISSING (no trust rule; bootstrap is an operator stub) | PROFILE | VALIDATION, TEMPLATE | IMPLEMENTED |
| AR-P1-01 IAM bootstrap template | P1 | CF-RULE-050…056, 061…063, LL-05, LL-11, LL-12 | MISSING | PROFILE | TEMPLATE | PARTIALLY_IMPLEMENTED (operator mode: CI role, execution role, workload boundary; CI-run bootstrap role and external-repo pair deferred) |
| AR-P1-02 Engine template with catalog + fake CLI tests | P1 | CF-RULE-002, 030…038, 092 | ALREADY IMPLEMENTED (catalog, change sets, fake AWS) | PROFILE | TEMPLATE | ALREADY_PRESENT (extended by P1-12, P0-06) |
| AR-P1-03 Two step roles: validate (no credentials) → deploy (OIDC) | P1 | CF-RULE-040…047, 049, LL-01, LL-02 | CONFLICTED (ADR 0004 deploy-only; ASIA reinstated validation in ADR 0011) | CI | TEMPLATE | IMPLEMENTED |
| AR-P1-04 Complete CloudFormation standard | P1 | 02_ENGINEERING_STANDARDS.md | MISSING (3-line stubs) | PROFILE | STANDARD | IMPLEMENTED (portable subset; project-specific rules excluded) |
| AR-P1-05 Negative fixtures fail for the declared rule + rule coverage | P1 | CF-RULE-091, 096, GAP-008 | PARTIALLY (exit code + "FAIL" only) | PROFILE | VALIDATION | IMPLEMENTED |
| AR-P1-06 Static checks (Export, literals, size, EnvironmentName, extension, parameter source) | P1 | CF-RULE-004, 010, 011, 015, 016, 060, 074 | PARTIALLY (size only, in catalog loader) | PROFILE | VALIDATION | PARTIALLY_IMPLEMENTED (TPL-01 Export/ImportValue, TPL-02 literal account/partition, TPL-03…06; size kept; EnvironmentName-without-Default, single extension, policy budget, parameter-source check deferred) |
| AR-P1-07 Stack-development skill | P1 | CF-RULE-003, 035, LL-07, LL-08 | PARTIALLY (`cloudformation-change` exists, generic) | PROFILE | SKILL | IMPLEMENTED (extends existing skill; no new skill) |
| AR-P1-08 Account inspection before first ADR | P1 | CF-RULE-105, LL-14 | ALREADY IMPLEMENTED (`aws-infrastructure-inspection` skill) | PROFILE | SKILL | ALREADY_PRESENT |
| AR-P1-09 Work registry consistency | P1 | CF-RULE-104, GAP-011 | ALREADY IMPLEMENTED (`work_registry.py check`, doctor `work.registry`) | CORE | DOCTOR | ALREADY_PRESENT |
| AR-P1-10 Tool versions verified and recorded | P1 | CF-RULE-090, GAP-009 | PARTIALLY (Guard checksum on bootstrap; versions not compared) | CORE/PROFILE | VALIDATION | DEFERRED |
| AR-P1-11 "Push to deploy branch = deploy" | P1 | STD-AGT-2, GAP-006 | MISSING | PROFILE | DOCUMENTATION | IMPLEMENTED (instruction; branch protection stays an opt-in hook) |
| AR-P1-12 Global parameter preflight | P1 | CF-RULE-098, GAP-027 | MISSING | PROFILE | TEMPLATE, TEST | IMPLEMENTED |
| AR-P2-01 Protected-stack-operation skill | P2 | CF-RULE-036, 106, LL-15 | MISSING | PROFILE | SKILL | DEFERRED |
| AR-P2-02 Post-deploy stack policy/termination check | P2 | CF-RULE-036, GAP-014 | MISSING | PROFILE | VALIDATION | DEFERRED (needs AWS) |
| AR-P2-03 Access Analyzer validate-policy | P2 | GAP-016 | MISSING | PROFILE | VALIDATION | DEFERRED (needs credentials) |
| AR-P2-04 Generated documentation numbers | P2 | CF-RULE-095 | NOT APPLICABLE (template docs carry no counts) | CORE | DOCTOR | NOT_APPLICABLE |
| AR-P2-05 Security claim → rule id convention | P2 | STD-DOC-3, LL-13 | MISSING | CORE | STANDARD | IMPLEMENTED (security standard cites Guard rule names) |
| AR-P2-06 Versioned SSM contract template | P2 | CF-RULE-093 | PARTIALLY (`environment_contracts.py`) | PROFILE | TEMPLATE | DEFERRED |
| AR-P2-07 `Fn::GetStackOutput` / native pre-deployment validation | P2 | LL-04, 02 §8 | MISSING (unverified claims in audit) | PROFILE | STANDARD | DEFERRED (official behaviour not verified) |
| AR-P2-08 Bootstrap via S3 TemplateURL | P2 | LL-10, ASIA ADR 0013 | MISSING (not needed yet: shipped bootstrap template 9,832 B, limit 51,200 B) | PROFILE | TEMPLATE | DEFERRED |

## Detail per proposal

Each block: description · current gap · recommended change · acceptance · regression tests · risks.

### P0

**AR-P0-01.** Every relative link, backticked repository path and `python scripts/project.py <cmd>`
citation in agent entry points must exist. Gap: doctor checked only links in AGENTS.md/CLAUDE.md;
skills and `docs/agent/**` unchecked; commands unchecked. Change: one stdlib module in the core
(`agentready/doctor/references.py`), used by `agentready doctor` (`guidance.references` widened to
skills and `docs/agent/**`) and rendered into generated projects as `scripts/reference_check.py`
(gate stage), following the existing `*_source` injection pattern. Placeholders (`<env>`, `*`,
`{…}`), URLs and ADR/work history are out of scope. Acceptance: missing file, missing directory,
missing linked document and unknown subcommand fail; valid references and placeholders pass.
Tests: RT-DOC-01, RT-DOC-02. Risk: false positives on prose paths → limited to backticked tokens
with `/` that start with a known top-level entry.

**AR-P0-02.** Gap: `parameters/` is described as a live input directory and a template
`parameters/sandbox.json` is shipped although the engine never reads it (ASIA removed it, ADR
0002). Change: remove `parameters/`, rewrite architecture/module-placement/context-efficiency
standards around `stacks/<domain>/`, catalog, `stacks/bootstrap/` (outside the catalog) and the
configuration sources. Acceptance/test: RT-GEN-01 (no `parameters/` dir, no reference).

**AR-P0-03.** Change: type-selected Guard rules for `AWS::IAM::Role|ManagedPolicy|Policy|RolePolicy|
User|Group`: no `Action: '*'`, no `NotAction` in Allow, no wildcard IAM actions, no
`<service>:*` on `Resource: '*'`, no AWS administrator managed policies (literal or `Fn::Sub`),
`iam:PassRole` scoped with `iam:PassedToService`, no `AWS::IAM::AccessKey`. Scalar and list forms.
Indeterminate forms fail (Guard) or are rejected by `template_checks.py` (`Ref` to a parameter
in `ManagedPolicyArns`). Tests: RT-GRD-01, RT-GRD-02 + renamed-resource variants.
Risk: Guard 3.2.1 ignores `Metadata.guard.SuppressedRules` (probed) → exceptions require an
explicit, reviewed policy change plus ADR.

**AR-P0-04.** State: AgentReady's `cert` already starts with an automatic step (ADR 0004), unlike
ASIA. Missing: the lint. Change: `scripts/pipeline_check.py` (PyYAML from the cfn-lint toolchain):
no manual first step in any pipeline; AWS steps `oidc: true` + `deployment`; no static AWS keys;
no installers in OIDC steps; images pinned (deploy: exact tag or digest; validation: digest);
custom deploy pipelines check the branch; validation step without OIDC precedes every deploying
pipeline (policy constant, opt-out with ADR). Tests: RT-CI-01…04, RT-CI-06.

**AR-P0-05.** Change: CFN docs drop `standards/python.md`, `uv.lock`; `context.py` verify hint is
family-aware; documented `context --next` (unsupported in both families) replaced by `context`.
Tests: RT-GEN-02, RT-DOC-04 (`project.py <cmd> --help` for every subcommand).

**AR-P0-06.** AgentReady's gate differs from ASIA's (row-wise Bash inspection instead of one
`length()` query). Change: the fake AWS CLI evaluates the engine's exact queries on recorded
`describe-change-set` JSON (Add, Modify False/True/Conditional/null, Remove, Import, Dynamic,
SyncWithActual, nested stack, non-Resource change); query strings are pinned by a test. The CLI
auto-paginates `DescribeChangeSet` (botocore `paginators-1.json`, `result_key: Changes`), so the
query sees every change. Test: RT-ENG-01.

**AR-P0-07.** Change: core stdlib scanner (`agentready/identifier_scan.py`) rendered as
`scripts/identifier_scan.py` gate stage; reports file:line and kind, never the value; documented
example IDs allowed; optional untracked deny-list for group/person names. Also applied to
AgentReady's own templates in the generator test suite. Test: RT-SEC-01.

**AR-P0-08.** Change: Guard `iam_role_trust_restricted` on every role: no `*`/`NotPrincipal`;
AWS principals only same-account (`${AWS::AccountId}` in `Fn::Sub` or `Ref AWS::AccountId`);
account root requires `aws:PrincipalArn`; federated trust requires `aud` (StringEquals) and a
non-wildcard `sub`. `policies/workload.guard` for catalog stacks: every role has a permissions
boundary. `stacks/bootstrap/` gets `policies/bootstrap.guard` (rules by trust type) and
`scripts/bootstrap.sh` runs the full static preflight before any AWS write and again on apply.
Tests: RT-GRD-04, RT-GRD-05, RT-GRD-08, RT-BOOT-04.

### P1

**AR-P1-01.** Five identities are justified when the bootstrap itself runs in CI (ASIA). The
default AgentReady mode is operator bootstrap, which needs three: CI deployment role (OIDC
`aud`+`sub`), CloudFormation execution role, workload boundary. Template
`stacks/bootstrap/deployment-identities.yaml`, parameters only (no IDs). Deferred: CI bootstrap
role, external-repository pair, S3 delivery. Tests: Guard + preflight on the template.

**AR-P1-03.** Decision: ASIA's latest reference (ADR 0011) and CF-RULE-046 → credential-free
validation step (digest-pinned Python image, pinned cfn-lint, checksum-verified Guard) before every
deploying pipeline; deploy steps keep the AWS CLI image and install nothing. Supersedes ADR 0004
for this point only (AgentReady ADR 0006).

**AR-P1-04 / AR-P1-07 / AR-P1-11.** Standards rewritten from rules marked portable (`aws`,
`cloudformation`, `universal`, `ci-provider`, `requires-configuration`); `project-specific` rules
(CF-RULE-019, 049) and ASIA names/domains excluded. The `cloudformation-change` skill gains the
stack-development procedure (search analogue → domain/stage → auto/manual → catalog `-` → IAM via
bootstrap → validate → enable in a separate commit).

**AR-P1-05.** Each negative Guard fixture declares `Metadata.TestExpectation.Rule`; the check
requires that rule in Guard's JSON failures, and every Guard rule must be the target of at least
one negative fixture.

**AR-P1-12.** `deploy.sh` resolves parameters of all selected stacks before the first
`create-change-set`; outputs of stacks created earlier in the same run come from their declared
`Outputs` (fail-closed static scan). No multi-stack atomicity is claimed. Test: RT-ENG-04.

### P2 and deferred items

Deferred items keep their IDs in `08_FINAL_HANDOFF.md`. Rationale: they need live AWS credentials
(P2-02, P2-03), unverified official behaviour (P2-07), or are independent extensions with no
current consumer (P2-01, P2-06, P2-08, P1-10).

## Rule disposition (77 rules)

Adopted = enforced by an automatic check or by the engine in generated projects. Adapted =
carried into a standard, skill, template default or configurable option without a
dedicated automatic check. Excluded = project-specific. Deferred = traced in
`08_FINAL_HANDOFF.md`.

| Disposition | Count | Rules (CF-RULE-) |
| --- | ---: | --- |
| Adopted | 39 | 002, 011, 012, 013 (no OwnershipControls check), 015, 016, 017, 030, 031, 032, 033, 034, 037, 040, 041, 042, 044, 046, 048, 051, 052, 053, 055, 056, 057, 058, 061, 062, 063, 066, 067, 084, 091, 092, 096, 097, 098, 100, 104 |
| Adapted | 29 | 001, 003, 010, 014, 018, 035, 036, 038, 043, 045, 047, 050, 054, 059, 064, 065, 070, 072, 074, 080, 081, 082, 083, 090, 094, 101, 103, 105, 106 |
| Excluded | 2 | 019, 049 (project policies; 049 generalized as "image per step role", see AD-05) |
| Deferred | 7 | 004, 060, 071, 073, 093, 095, 102 |

Registry check: 77 rules, IDs unique (gaps by design), cross-references to GAP IDs resolve;
lessons are referenced from `04_LESSONS_LEARNED.md` to rules, not the reverse. Review
corrections R-01…R-21 of `09_INDEPENDENT_REVIEW.md` were applied before classification
(for example CF-RULE-067 and 098 exist only because of R-02/R-03; 050/061/070/072 are
SHOULD per R-13). Contradictions noted and resolved in favour of the registry: 02 headings
that say MUST where the registry says SHOULD (014, 034, 035, 043, 060, 098, 101); 08
lacks rule IDs; 01 still cites `.gitignore:19`; the `origin/dev` reference supersedes the
audit for 045/053 (Deny on the bootstrap stack is now Guard-checked there, and is a
mandatory BST-04 rule here).
