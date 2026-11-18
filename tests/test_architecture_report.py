from __future__ import annotations

import threading
from pathlib import Path

import pytest

from agentready.architecture_report import MARKER, _wait_for_pdf, render_report


def make_project(root: Path) -> Path:
    package = root / "src" / "sample"
    modules = package / "modules"
    for name in ("accounts", "billing"):
        (modules / name).mkdir(parents=True)
    (modules / "accounts" / "service.py").write_text(
        "from sample.modules.billing.application import InvoiceService\n", encoding="utf-8"
    )
    (modules / "billing" / "application.py").write_text(
        "class InvoiceService: pass\n", encoding="utf-8"
    )
    cards = root / "docs" / "modules"
    cards.mkdir(parents=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "README.md").write_text(
        "# Sample project\nA local billing application.\n", encoding="utf-8"
    )
    (root / "docs/ARCHITECTURE.md").write_text(
        "# Architecture\nTwo capability modules.\n\n## Functional flows\n\n"
        "- Account requests create invoices.\n",
        encoding="utf-8",
    )
    (cards / "accounts.md").write_text(
        "# accounts\nResponsibility: Manage customer account lifecycle.\n"
        "Public application surface: Not documented.\n"
        "External boundaries: Calls billing when invoicing.\n"
        "Tests: tests/modules/accounts/test_service.py.\n",
        encoding="utf-8",
    )
    (cards / "billing.md").write_text(
        "# billing\nResponsibility: Create and track customer invoices.\n"
        "Public application surface: InvoiceService.\n"
        "External boundaries: No external boundary documented.\nTests: Not documented.\n",
        encoding="utf-8",
    )
    return root


def test_multi_module_report_has_provenance_and_escaped_content(tmp_path: Path) -> None:
    root = make_project(tmp_path / "sample-project")
    card = root / "docs/modules/accounts.md"
    card.write_text(
        card.read_text(encoding="utf-8").replace(
            "Manage customer", "Manage <script>alert('x')</script> customer"
        ),
        encoding="utf-8",
    )
    output = render_report(root)
    document = output.read_text(encoding="utf-8")
    assert "DECLARED" in document and "DERIVED" in document and "UNKNOWN" in document
    assert "accounts</code> -&gt; <code>billing" in document
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in document
    assert "<script>alert" not in document
    assert "window.print()" in document and "@media print" in document
    assert "Account requests create invoices" in document
    assert "README.md" in document and "docs/ARCHITECTURE.md" in document
    assert "<svg" in document and "#overview" in document
    assert MARKER in document


def test_render_is_deterministic_and_check_detects_drift(tmp_path: Path) -> None:
    root = make_project(tmp_path / "sample-project")
    output = render_report(root)
    first = output.read_bytes()
    assert render_report(root) == output
    assert output.read_bytes() == first
    assert render_report(root, check=True) == output
    output.write_text("hand edit", encoding="utf-8")
    with pytest.raises(ValueError, match="stale"):
        render_report(root, check=True)
    with pytest.raises(ValueError, match="unowned"):
        render_report(root)


def test_missing_module_metadata_is_reported_as_unknown(tmp_path: Path) -> None:
    root = make_project(tmp_path / "sample-project")
    (root / "docs/modules/billing.md").unlink()
    output = render_report(root)
    assert "docs/modules/billing.md" in output.read_text(encoding="utf-8")
    assert 'class="badge unknown">UNKNOWN' in output.read_text(encoding="utf-8")


def test_unavailable_local_browser_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_project(tmp_path / "sample-project")
    monkeypatch.setattr("agentready.architecture_report._edge_binary", lambda: None)
    with pytest.raises(ValueError, match="requires a local Microsoft Edge or Chromium"):
        render_report(root, format="pdf")
    assert not (root / "docs/generated/architecture/index.html").exists()


def test_output_symlink_is_rejected_and_external_path_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path / "sample-project")
    outside = tmp_path / "outside.html"
    with pytest.raises(ValueError, match="escapes project root"):
        render_report(root, output=outside)
    destination = root / "docs/generated/architecture/index.html"
    destination.parent.mkdir(parents=True)
    try:
        destination.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are unavailable")
    with pytest.raises(ValueError, match="symlink"):
        render_report(root)


def test_package_alias_and_relative_module_imports_are_derived(tmp_path: Path) -> None:
    root = make_project(tmp_path / "sample-project")
    source = root / "src/sample/modules/accounts/application/service.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "from sample.modules import billing\nfrom ...billing.application import InvoiceService\n",
        encoding="utf-8",
    )
    document = render_report(root).read_text(encoding="utf-8")
    assert "accounts</code> -&gt; <code>billing" in document


def test_cloudformation_catalog_templates_and_references_render(tmp_path: Path) -> None:
    root = tmp_path / "infrastructure-project"
    (root / "stacks/storage").mkdir(parents=True)
    (root / "docs/infrastructure").mkdir(parents=True)
    (root / "stacks/catalog.conf").write_text(
        "01-storage artifact-storage stacks/storage/artifacts.yaml dev,prod auto\n",
        encoding="utf-8",
    )
    (root / "stacks/storage/artifacts.yaml").write_text(
        "Parameters:\n  BucketName:\n    Type: String\nResources:\n"
        "  ArtifactBucket:\n    Type: AWS::S3::Bucket\n"
        "  BucketPolicy:\n    Type: AWS::S3::BucketPolicy\n"
        "    Properties:\n      Bucket: !Ref ArtifactBucket\n"
        "Outputs:\n  BucketArn:\n    Value: !GetAtt ArtifactBucket.Arn\n",
        encoding="utf-8",
    )
    (root / "docs/ARCHITECTURE.md").write_text(
        "# Architecture\nCatalog owns deployment order.\n", encoding="utf-8"
    )
    (root / "docs/infrastructure/ENGINEERING.md").write_text(
        "## Optional deployment configuration\n\nBitbucket OIDC deployment.\n\n"
        "## Other\nIgnored.\n",
        encoding="utf-8",
    )
    document = render_report(root).read_text(encoding="utf-8")
    assert "artifact-storage" in document and "AWS::S3::Bucket" in document
    assert "ArtifactBucket" in document and "BucketPolicy" in document
    assert "dev,prod" in document and "Bitbucket OIDC deployment" in document
    assert "DERIVED" in document


def test_hybrid_report_finds_infrastructure_relative_catalog(tmp_path: Path) -> None:
    root = make_project(tmp_path / "hybrid-project")
    catalog = root / "infrastructure/stacks/catalog.conf"
    catalog.parent.mkdir(parents=True)
    catalog.write_text(
        "01-storage artifact-storage stacks/storage/artifacts.yaml - auto\n",
        encoding="utf-8",
    )
    template = root / "infrastructure/stacks/storage/artifacts.yaml"
    template.parent.mkdir(parents=True)
    template.write_text(
        "Resources:\n  ArtifactBucket:\n    Type: AWS::S3::Bucket\n", encoding="utf-8"
    )
    document = render_report(root).read_text(encoding="utf-8")
    assert "Hybrid" in document
    assert "artifact-storage" in document
    assert "infrastructure/stacks/storage/artifacts.yaml" in document


def test_pdf_waits_for_delayed_browser_output(tmp_path: Path) -> None:
    output = tmp_path / "report.pdf"
    writer = threading.Timer(0.15, lambda: output.write_bytes(b"%PDF-1.7\ncontent"))
    writer.start()
    assert _wait_for_pdf(output, timeout=2)
    writer.join()


@pytest.mark.parametrize(
    ("bucket_type", "expected"),
    [
        ("AWS::S3::Bucket # upload storage", "AWS::S3::Bucket"),
        ('"AWS::S3::Bucket"', "type UNKNOWN"),
    ],
)
def test_resource_types_stay_associated_with_their_resource(
    tmp_path: Path, bucket_type: str, expected: str
) -> None:
    from agentready.architecture_report import build_model

    stacks = tmp_path / "stacks"
    stacks.mkdir()
    (stacks / "catalog.conf").write_text("01 data stacks/data.yaml - auto\n", encoding="utf-8")
    (stacks / "data.yaml").write_text(
        f"Resources:\n  Bucket:\n    Type: {bucket_type}\n"
        "  Table:\n    Type: AWS::DynamoDB::Table\n",
        encoding="utf-8",
    )
    model = build_model(tmp_path)
    resources = dict(model.capabilities[0].evidence)["Resources"].value
    assert resources == f"Bucket ({expected}), Table (AWS::DynamoDB::Table)"
