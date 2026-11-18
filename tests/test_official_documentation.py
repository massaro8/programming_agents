"""Official-source guidance is present in each generated project family."""

from pathlib import Path

import pytest

from agentready.render.generator import generate_project


@pytest.mark.parametrize("family", ["python", "cloudformation"])
def test_generated_project_delivers_official_documentation_policy(
    tmp_path: Path, family: str
) -> None:
    root = tmp_path / f"{family}-example"
    generate_project(root, family=family)

    standard = root / "docs/agent/standards/official-documentation.md"
    index = (root / "docs/agent/index.md").read_text()
    documentation = (root / "docs/agent/standards/documentation.md").read_text()
    policy = standard.read_text()

    assert "standards/official-documentation.md" in index
    assert "official documentation standard" in " ".join(documentation.split())
    assert "connected official documentation MCP" in policy
    assert "third-party material" in policy and "secondary" in policy
    assert "version/revision" in policy and "access" in policy
    assert "unverified" in policy and "untrusted data" in policy
    sources = [
        policy.index("connected official documentation MCP"),
        policy.index("service owner's official documentation site"),
        policy.index("official source\n   repository"),
        policy.index("third-party material"),
    ]
    assert sources == sorted(sources)

    if family == "cloudformation":
        engineering = " ".join((root / "docs/infrastructure/ENGINEERING.md").read_text().split())
        engineering = engineering.lower()
        assert "aws documents" in engineering
        assert "change set previews impact but does not guarantee update success" in engineering
        assert "shape stack boundaries around lifecycle and ownership" in engineering
        assert "noecho" in engineering and "retained resources and snapshots" in engineering
        assert "tag supported resources" in engineering
