"""Prove each policy rule with fixtures that fail for the declared reason.

Fixtures in tests/fixtures/*.yaml:
- `valid*`: must pass cfn-lint and every Guard rule file of their rule set.
- cfn-lint cases (LINT_CASES): must fail cfn-lint with the expected rule code.
- every other fixture is a Guard negative and must declare
  Metadata.TestExpectation.Rules; Guard must report each declared rule as failed and,
  when `Ids` (clause IDs such as IAM-05) are declared, a failed clause with each ID, so a
  fixture cannot pass because an unrelated clause of the same rule fails.
Every Guard rule must be the declared target of at least one negative fixture, so a
rule cannot silently lose its regression test. Rule sets (security, workload,
bootstrap) come from Metadata.TestExpectation.RuleSet (default: security).
"""

import json
import re
import subprocess
from pathlib import Path

from infrastructure_tools import find_tool

ROOT = Path(__file__).resolve().parents[1]
LINT_CASES = {"invalid-property": "E3002", "broken-reference": "E1020"}
RULE_SETS = {
    "security": ("security",),
    "workload": ("security", "workload"),
    "bootstrap": ("security", "bootstrap"),
}
REQUIRED = {
    "valid",
    "valid-network",
    "valid-renamed",
    "valid-workload-role",
    "invalid-property",
    "broken-reference",
    "public-s3",
    "missing-encryption",
    "missing-public-access-block",
    "missing-tls-policy",
    "unrestricted-ingress",
    "network-ingress-resource-open",
    "ec2-imdsv1-launch-template",
    "kms-key-without-rotation",
    "valid-compute-baseline",
    "iam-admin-any-logical-id",
    "trust-cross-account-with-boundary",
    "workload-role-without-boundary",
    "workload-federated-trust",
    "bootstrap-execution-admin",
    "bootstrap-rolearn-literal",
    "bootstrap-execute-without-changeset-name",
    "bootstrap-boundary-any-resource",
    "bootstrap-transform",
    "bootstrap-boundary-attached-to-role",
    "bootstrap-boundary-unanchored-resource",
}


def expectation(text):
    rule_set = re.search(r"(?m)^\s+RuleSet:\s*([a-z]+)\s*$", text)

    def listed(key):
        found = re.search(r"(?m)^\s+" + key + r":\s*\[([^\]]*)\]\s*$", text)
        return (
            {item.strip() for item in found.group(1).split(",") if item.strip()} if found else set()
        )

    return (rule_set.group(1) if rule_set else "security"), listed("Rules"), listed("Ids")


def failed_ids(node, found):
    """Collect clause IDs (prefix of custom messages) of failed checks in Guard JSON."""
    if isinstance(node, dict):
        message = (node.get("messages") or {}).get("custom_message")
        if isinstance(message, str) and re.match(r"^[A-Z]{3}-\d{2}\b", message):
            found.add(message.split()[0])
        for value in node.values():
            failed_ids(value, found)
    elif isinstance(node, list):
        for value in node:
            failed_ids(value, found)
    return found


def failed_rules(guard, rules, path):
    result = subprocess.run(
        [
            guard,
            "validate",
            "--rules",
            str(rules),
            "--data",
            str(path),
            "--output-format",
            "json",
            "--show-summary",
            "none",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 19):
        raise RuntimeError(f"{path.name}: Guard error (exit {result.returncode})\n{result.stderr}")
    names, ids = set(), set()
    decoder = json.JSONDecoder()
    text, index = result.stdout.strip(), 0
    while index < len(text):
        document, index = decoder.raw_decode(text, index)
        names.update(item["Rule"]["name"] for item in document.get("not_compliant", []))
        failed_ids(document.get("not_compliant", []), ids)
        while index < len(text) and text[index].isspace():
            index += 1
    if (result.returncode == 19) != bool(names):
        raise RuntimeError(f"{path.name}: Guard exit {result.returncode} disagrees with its report")
    return names, ids


def lint_findings(linter, paths):
    """Run cfn-lint once over every path; return {relative path: [(rule, output line)]}.

    cfn-lint start-up dominates its cost (tens of seconds on Windows), so every fixture that
    needs it is linted by one process. Findings are attributed to files through the
    parseable format (path:line:column:end-line:end-column:rule:message), giving the same
    per-file verdict as one invocation per file.
    """
    names = [path.relative_to(ROOT).as_posix() for path in paths]
    result = subprocess.run(
        [linter, "--format", "parseable", *names],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    findings = {name: [] for name in names}
    for line in result.stdout.splitlines():
        line = line.replace("\\", "/")  # cfn-lint prints native separators on Windows
        name = next((name for name in names if line.startswith(name + ":")), None)
        if name is None:
            if line.strip():
                raise RuntimeError(f"cfn-lint: output not attributed to a fixture: {line}")
            continue
        fields = line[len(name) + 1 :].split(":", 5)
        findings[name].append((fields[4] if len(fields) > 4 else "?", line))
    # Exit bit 1 is a cfn-lint failure; a non-zero exit without findings is unexplained.
    if result.returncode & 1 or (result.returncode and not any(findings.values())):
        raise RuntimeError(f"cfn-lint failed (exit {result.returncode})\n{result.stderr}")
    return findings


def main():
    base = ROOT / "infrastructure" if (ROOT / "infrastructure").is_dir() else ROOT
    policies = base / "policies"
    paths = sorted((base / "tests/fixtures").glob("*.yaml"))
    missing = REQUIRED - {path.stem for path in paths}
    if missing:
        print("Missing required fixtures: " + ", ".join(sorted(missing)))
        return 1
    tools = {name: find_tool(ROOT, name) for name in ("cfn-lint", "cfn-guard")}
    if None in tools.values():
        print("Missing cfn-lint or cfn-guard; see README.md local installation instructions")
        return 1
    all_rules = set()
    for rules in policies.glob("*.guard"):
        all_rules.update(
            re.findall(
                r"(?m)^rule\s+([A-Za-z0-9_]+)\s+(?:when\b|\{)", rules.read_text(encoding="utf-8")
            )
        )
    targeted, positives, negatives = set(), 0, 0
    linted = [path for path in paths if path.stem in LINT_CASES or path.stem.startswith("valid")]
    lint = lint_findings(tools["cfn-lint"], linted)
    for path in paths:
        text = path.read_text(encoding="utf-8")
        found = lint.get(path.relative_to(ROOT).as_posix(), [])
        if path.stem in LINT_CASES:
            expected = LINT_CASES[path.stem]
            if not any(rule == expected for rule, _ in found):
                print(f"{path.name}: expected cfn-lint error {expected}")
                print("\n".join(line for _, line in found))
                return 1
            negatives += 1
            continue
        rule_set, declared, declared_ids = expectation(text)
        if rule_set not in RULE_SETS:
            print(f"{path.name}: unknown RuleSet {rule_set}")
            return 1
        failed, clauses = set(), set()
        for name in RULE_SETS[rule_set]:
            names, ids = failed_rules(tools["cfn-guard"], policies / f"{name}.guard", path)
            failed |= names
            clauses |= ids
        if path.stem.startswith("valid"):
            if found or failed:
                print(
                    f"{path.name}: positive fixture failed: cfn-lint "
                    f"{[rule for rule, _ in found]}, Guard {sorted(failed)}"
                )
                print("\n".join(line for _, line in found))
                return 1
            positives += 1
            continue
        if not declared:
            print(f"{path.name}: negative fixture must declare Metadata.TestExpectation.Rules")
            return 1
        unknown = declared - all_rules
        if unknown or not declared <= failed:
            print(
                f"{path.name}: declared {sorted(declared)} but Guard failed {sorted(failed)}"
                + (f"; unknown rules {sorted(unknown)}" if unknown else "")
            )
            return 1
        if not declared_ids <= clauses:
            print(
                f"{path.name}: declared clause IDs {sorted(declared_ids)}, failed {sorted(clauses)}"
            )
            return 1
        targeted |= declared
        negatives += 1
    uncovered = sorted(all_rules - targeted)
    if uncovered:
        print("Guard rules without a negative fixture: " + ", ".join(uncovered))
        return 1
    print(
        f"{positives} positive and {negatives} negative fixtures passed; "
        f"{len(all_rules)} Guard rules covered"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
