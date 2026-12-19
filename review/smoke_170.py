"""Run the previous release's independent UI, PDF and book checks on the new ZIP."""

import json
import sys
import tempfile
import zipfile
from pathlib import Path

import retest_160 as prior

with tempfile.TemporaryDirectory(prefix="independent160-") as tmp:
    root = Path(tmp)
    prior.kit = root / "release"
    with zipfile.ZipFile("book-kit-codex-1.7.0.zip") as archive:
        archive.extractall(prior.kit)
    sys.path.insert(0, str(prior.kit / "tests"))
    import make_fixture

    prior.fx = make_fixture
    data = {
        case.__name__: case(root / case.__name__)
        for case in (
            prior.ui,
            prior.pdf,
            prior.office,
            prior.chapter_case,
            prior.carry,
            prior.configuration,
            prior.supplement,
        )
    }
    assert data["chapter_case"]["after"]["needs_review"] == ["ch-2", "cross"]
    assert not data["carry"]["code_issued"] and data["carry"]["carried"][0]["stale_evidence"]
    assert not data["configuration"]["output_changed"] and data["configuration"]["actual_level"] == 1
    assert data["office"][".docx"]["body"].count("10² = 100") == 2
    assert all(f"bubbleSize={size}" in data["office"][".pptx"]["body"] for size in (8421, 1763))
    assert data["pdf"]["empty"] == ["p.12"] and data["pdf"]["next"] == 21
    assert "supplement.text_empty" in data["supplement"]["build_errors"]
    assert not any(data["ui"][k] for k in ["hidden_focus_count", "overflow", "errors"])
    assert data["ui"]["opened"] and data["ui"]["escape"] and data["ui"]["pages_checked"] == 60
    print(json.dumps(data, ensure_ascii=False, indent=2))
