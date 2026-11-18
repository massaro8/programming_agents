"""Offline evaluator for the exact `describe-change-set --query` strings the deploy engine uses.

The AWS CLI simulator calls this helper when MOCK_CHANGESET_JSON points at a recorded
`describe-change-set` response. Only the query strings listed in SUPPORTED are accepted, so a
change to a query in cfn_lib.sh without updating this evaluator fails closed (exit 99).
Output follows AWS CLI `--output text`: tab-separated columns, null as None, booleans True/False.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROWS_QUERY = "Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType,Replacement]"
UNSUPPORTED_QUERY = (
    "length(Changes[?Type!='Resource' || "
    "ResourceChange.ResourceType=='AWS::CloudFormation::Stack'])"
)
SUPPORTED = (ROWS_QUERY, UNSUPPORTED_QUERY)


def text(value: Any) -> str:
    """Render one scalar the way `--output text` does."""
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def rows(document: dict[str, Any]) -> list[str]:
    """JMESPath projection: changes without a ResourceChange object are dropped (null)."""
    lines = []
    for change in document.get("Changes") or []:
        resource = change.get("ResourceChange")
        if resource is None:
            continue
        keys = ("Action", "LogicalResourceId", "ResourceType", "Replacement")
        lines.append("\t".join(text(resource.get(key)) for key in keys))
    return lines


def unsupported(document: dict[str, Any]) -> int:
    count = 0
    for change in document.get("Changes") or []:
        resource = change.get("ResourceChange") or {}
        if (
            change.get("Type") != "Resource"
            or resource.get("ResourceType") == "AWS::CloudFormation::Stack"
        ):
            count += 1
    return count


def evaluate(document: dict[str, Any], query: str) -> str:
    if query == ROWS_QUERY:
        return "\n".join(rows(document)) or "None"
    if query == UNSUPPORTED_QUERY:
        return str(unsupported(document))
    raise KeyError(query)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: changeset_query.py <describe-change-set.json> <query>", file=sys.stderr)
        return 99
    document = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    try:
        print(evaluate(document, argv[2]))
    except KeyError:
        print("Unsupported fake change-set query", file=sys.stderr)
        return 99
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
