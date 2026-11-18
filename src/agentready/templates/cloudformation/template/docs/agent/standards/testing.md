# Offline verification

`python scripts/project.py check` runs governance, references, identifier scan, template
and pipeline checks, cfn-lint, Guard, the fixture suite, the engine tests and the
bootstrap tests, all offline. Verify a work record with `python scripts/project.py verify --work WNNN`.

- A new or changed Guard rule needs a negative fixture in `tests/fixtures/` that declares
  `Metadata.TestExpectation.Rules: [<rule>]` (and `RuleSet` when not `security`);
  `scripts/fixture_check.py` fails if Guard does not report that exact rule or if any rule
  has no negative fixture. Positive fixtures start with `valid`.
- Engine behaviour is tested with the fake AWS CLI in `tests/engine/` against recorded
  change-set JSON; bootstrap behaviour in `tests/bootstrap/`. Never call AWS from tests.
- Static validation does not prove account-specific deployment success.
