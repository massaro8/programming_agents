"""Print the PyYAML interpreter and the cfn-lint/cfn-guard directories (tests only)."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
root = Path(".").resolve()
sys.path.insert(0, str(root / "scripts"))
from infrastructure_tools import find_tool, find_yaml_python  # noqa: E402

tools = {name: find_tool(root, name) for name in ("cfn-lint", "cfn-guard")}
python = find_yaml_python(root)
missing = [name for name, location in tools.items() if location is None] + (
    [] if python else ["PyYAML"]
)
if missing:
    raise SystemExit(
        "bootstrap tests need " + ", ".join(missing) + " (python scripts/project.py bootstrap)"
    )
print(python)
for location in tools.values():
    print(Path(location).parent)
