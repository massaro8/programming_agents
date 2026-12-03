from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import agentready
from agentready.identifier_scan import main, scan_project, scan_text

pytestmark = pytest.mark.security

ACCOUNT = "".join(["5", "3", "8", "2", "9", "4", "7", "1", "6", "0", "3", "8"])
KEY = "AKIA" + "QWERTYUIOPASDFGH"
SECRET = ("aB3" * 14)[:40]
UUID = "{" + "a1b2c3d4-1111-4222-8333-" + "9a8b7c6d5e4f" + "}"


def _kinds(text: str) -> set[str]:
    return {f.kind for f in scan_text(text, "f.txt")}


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        (f"role: arn:aws:iam::{ACCOUNT}:role/x", "aws-account-id"),
        (f"arn:aws:sns:eu-west-1:{ACCOUNT}:topic", "aws-account-id"),
        (f"AWS account id = {ACCOUNT}", "aws-account-id"),
        (f"key {KEY}", "aws-access-key"),
        (f"aws_secret_access_key = {SECRET}", "secret-key-assignment"),
        (f"repo uuid {UUID}", "bitbucket-uuid"),
        ("C:\\Users\\jdoe\\code", "user-home-path"),
        ("/home/jdoe/code", "user-home-path"),
        ("/Users/jdoe/code", "user-home-path"),
        ("-----BEGIN RSA PRIVATE KEY-----", "private-key"),
        ("-----BEGIN PRIVATE KEY-----", "private-key"),
    ],
)
def test_each_kind_is_detected(text: str, kind: str) -> None:
    assert _kinds(text) == {kind}


@pytest.mark.parametrize(
    "text",
    [
        "arn:aws:iam::123456789012:role/x",
        "account 111122223333 and 444455556666 and 000000000000 and 210987654321 and 999999999999",
        "AKIAIOSFODNN7EXAMPLE",
        "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "{00000000-0000-0000-0000-000000000000} {11111111-1111-1111-1111-111111111111}",
        "C:\\Users\\<user>\\x C:\\Users\\USERNAME\\x /home/runner/x /Users/<you>/x ${HOME}/home",
        "build 202611171234 timestamp",
        "-----BEGIN-----",
    ],
)
def test_documented_examples_and_placeholders_are_allowed(text: str) -> None:
    assert _kinds(text) == set()


def test_project_allowlist_and_denylist(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text(
        f"account {ACCOUNT}\nline two Contoso-Admins here\n", encoding="utf-8"
    )
    assert {f.kind for f in scan_project(tmp_path, use_git=False)} == {"aws-account-id"}
    (tmp_path / ".identifier-allowlist").write_text(f"# ok\n{ACCOUNT}\n", encoding="utf-8")
    assert scan_project(tmp_path, use_git=False) == []
    (tmp_path / ".identifier-denylist").write_text("# groups\ncontoso-admins\n", encoding="utf-8")
    found = scan_project(tmp_path, use_git=False)
    assert [(f.file, f.line, f.kind) for f in found] == [("a.txt", 2, "deny-list")]


def test_walk_skips_excluded_and_binary(tmp_path: Path) -> None:
    for rel in (".git/c", ".venv/x.txt", "node_modules/y.txt"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(KEY, encoding="utf-8")
    (tmp_path / "b.bin").write_bytes(b"\0" + KEY.encode())
    assert scan_project(tmp_path, use_git=False) == []


def test_output_never_contains_values(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "s.txt").write_text(
        f"{KEY}\narn:aws:iam::{ACCOUNT}:root\n{UUID}\n/home/jdoe\naws_secret_access_key={SECRET}\n",
        encoding="utf-8",
    )
    (tmp_path / ".identifier-denylist").write_text("jdoe\n", encoding="utf-8")
    assert main(["--root", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "s.txt:1: aws-access-key" in out
    for secret in (KEY, ACCOUNT, UUID[1:-1], "jdoe", SECRET):
        assert secret not in out


def test_git_listing_includes_untracked_but_not_ignored(tmp_path: Path) -> None:
    if subprocess.run(["git", "init", "-q", str(tmp_path)], check=False).returncode:
        pytest.skip("git unavailable")
    (tmp_path / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (tmp_path / "ignored.txt").write_text(KEY, encoding="utf-8")
    (tmp_path / "new.txt").write_text(KEY, encoding="utf-8")
    assert [f.file for f in scan_project(tmp_path)] == ["new.txt"]


def test_rt_sec_01_public_templates_have_no_sensitive_identifiers() -> None:
    root = Path(agentready.__file__).parent / "templates"
    assert [(f.file, f.line, f.kind) for f in scan_project(root, use_git=False)] == []


def test_generated_script_runs(tmp_path: Path) -> None:
    from agentready.render.generator import generate_project

    root = tmp_path / "infra-demo"
    generate_project(root, family="cloudformation")
    ok = subprocess.run(
        [sys.executable, "scripts/identifier_scan.py"], cwd=root, capture_output=True, text=True
    )
    assert (ok.returncode, ok.stdout) == (0, "")
    (root / "docs/leak.md").write_text(f"arn:aws:iam::{ACCOUNT}:root\n", encoding="utf-8")
    bad = subprocess.run(
        [sys.executable, "scripts/identifier_scan.py"], cwd=root, capture_output=True, text=True
    )
    assert bad.returncode == 1
    assert "docs/leak.md:1: aws-account-id" in bad.stdout and ACCOUNT not in bad.stdout
    assert ".identifier-denylist" in (root / ".gitignore").read_text(encoding="utf-8")
