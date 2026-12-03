"""Inject one privilege-escalation variant into a copy of the bootstrap template (tests only)."""

import sys

VARIANTS = {
    # Administrator access for the CloudFormation execution role (audit GAP-028).
    "admin-execution-role": (
        "              - Sid: CreateProjectBuckets\n                Effect: Allow\n",
        "              - Sid: Everything\n                Effect: Allow\n"
        "                Action: '*'\n                Resource: '*'\n"
        "              - Sid: CreateProjectBuckets\n                Effect: Allow\n",
    ),
    # Workload roles creatable without the permissions boundary.
    "unbounded-workload-roles": (
        "                Condition:\n                  StringEquals:\n"
        "                    iam:PermissionsBoundary: !Ref WorkloadBoundary\n",
        "",
    ),
    # CI deployment role able to rewrite IAM policies.
    "deployment-iam-write": (
        "                  - cloudformation:DeleteChangeSet\n",
        "                  - cloudformation:DeleteChangeSet\n"
        "                  - iam:PutRolePolicy\n",
    ),
    # CI deployment role assumable from any repository/environment.
    "wildcard-subject": ("oidc:sub: !Ref OidcSubject", "oidc:sub: '*'"),
    # Execution role trusted by another account (audit GAP-026 shape).
    "cross-account-execution": (
        "              Service: cloudformation.amazonaws.com\n",
        "              AWS: 'arn:aws:iam::210987654321:root'\n",
    ),
    # Changing the template after planning (apply must refuse).
    "changed-output": ("  ExecutionRoleArn:\n", "  ExecutionRoleArnChanged:\n"),
}

path, variant = sys.argv[1], sys.argv[2]
old, new = VARIANTS[variant]
with open(path, encoding="utf-8") as handle:
    text = handle.read()
if old not in text:
    raise SystemExit(f"variant {variant}: anchor not found")
with open(path, "w", encoding="utf-8", newline="\n") as handle:
    handle.write(text.replace(old, new, 1))
