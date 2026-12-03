"""Deliberate defects for smoke.sh negative cases. usage: smoke_mutate.py <case> <path>"""

import re
import sys
from pathlib import Path

ROGUE_ROLE = """AWSTemplateFormatVersion: '2010-09-09'
Description: Workload role without the permissions boundary.
Resources:
  Rogue:
    Type: AWS::IAM::Role
    Properties:
      Path: /bb/dev/workload/
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal: {Service: ec2.amazonaws.com}
            Action: sts:AssumeRole
"""


def main(case: str, path: Path) -> int:
    if case == "rogue-role":
        path.write_text(ROGUE_ROLE, encoding="utf-8", newline="\n")
        return 0
    text = path.read_text(encoding="utf-8")
    if case == "open-subject":
        # The AllowedPattern line that follows the OidcSubject parameter.
        new = re.sub(
            r"(\n  OidcSubject:\n    Type: String\n    AllowedPattern: ).*\n",
            lambda m: m.group(1) + "'^.*$'\n",
            text,
            count=1,
        )
    elif case == "drop-artifacts":
        new = re.sub(r"\n\s+artifacts:\n\s+- \.validation/\*\*", "", text, count=1)
    elif case == "drop-digest":
        new = re.sub(r"^image: (\S+)@sha256:[0-9a-f]+", r"image: \1", text, count=1, flags=re.M)
    else:
        print(f"unknown case {case}")
        return 2
    if new == text:
        print(f"{case}: mutation did not apply to {path}")
        return 1
    path.write_text(new, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], Path(sys.argv[2])))
