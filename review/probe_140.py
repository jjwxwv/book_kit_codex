"""Independent 1.4.0 review. Run from the project root with python -B -X utf8 review/probe_140.py.
Requires python-pptx. Set BOOKKIT_BROWSER to an Edge/Chromium executable for optional checks with Playwright. Uses temporary fixtures only. Audit parts and a user event are simulated.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

sys.path.insert(0, str(Path("tests").resolve()))
import make_fixture as fx


def call(root, name, *args):
    p = fx.run(name + ".py", *args, root=str(root))
    if p.returncode:
        raise RuntimeError(p.stdout + p.stderr)
    return json.loads(p.stdout)


def write(path, data):
    fx.write(str(path), data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))


def scan(root):
    return call(root, "scan_sources", "--status")


def chart(root):
    root.mkdir()
    call(root, "init_project")
    src = root / "sources/1 charts.pptx"

    def generate(last):
        prs = Presentation()
        for count, size in [(1, 41), (13, 2), (1, 3)]:
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            data = CategoryChartData()
            data.categories = [f"D{i + 1}" for i in range(size)]
            for n in range(count):
                vals = list(range(1, size + 1))
                if n == count - 1:
                    vals[-1] = last
                if size == 3:
                    vals = [100, None, 300]
                data.add_series(f"Group{n + 1}", vals)
            slide.shapes.add_chart(
                XL_CHART_TYPE.LINE, Inches(1), Inches(1), Inches(7), Inches(4), data
            )
        prs.save(src)
        result = call(root, "extract_office", "--all")
        assert not result["failed"]
        state = scan(root)
        (item,) = state["extract"]
        return item, (root / item["read"]).read_text(encoding="utf8").split("## Slide ")[1:], state

    first, before, _ = generate(8765)
    text = '---\nsource: {path}\nread_id: {read_id}\nchapter: "1"\n---\n\n# Units\n'.format(**first)
    for n in range(1, 4):
        text += f"\n## U{n} [s.{n}] (important) Line graph\n- teaches: Data from chart {n}, categories starting at D1.\n"
    write(root / first["extraction"], text)
    call(root, "sync_state", "--stamp")
    second, after, state = generate(9876)
    with zipfile.ZipFile(src) as z:
        values = [b"9876" in z.read(f"ppt/charts/chart{i}.xml") for i in (1, 2)]
    return {
        "source_value_9876_in_chart_xml": values,
        "value_in_markdown": ["9876" in s for s in after[:2]],
        "converted_slides_equal": [a == b for a, b in zip(before, after)],
        "last_lines": [s.strip().splitlines()[-1] for s in after],
        "unread_visuals": state.get("unread_visuals"),
        "reason": second["reason"],
        "keep": second.get("keep"),
        "read_ranges": second.get("read_ranges"),
    }


def project(root, level):
    fx.make_project(str(root), level)
    call(root, "sync_state", "--plan")
    call(root, "build_book")
    assert call(root, "validate_book")["status"] == "PASS"
    return root


def audit(root, level, labels, finding=None):
    a = scan(root)["audit"]
    n = a["next"]
    assert a["review_id"]
    for label in labels:
        data = {
            "level": level,
            "review_id": a["review_id"],
            "findings": [finding] if label == "ch-1" and finding is not None else [],
        }
        write(root / f".book-state/audits/audit-{n}.part-{label}.json", data)
    return call(root, "sync_state", "--merge-audit", "--mode", "full")["audit"]


def rendered(root, page, selector):
    if not os.environ.get("BOOKKIT_BROWSER"):
        return None
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["BOOKKIT_BROWSER"])
        tab = browser.new_page(offline=True)
        tab.goto((root / "book" / page).resolve().as_uri())
        loc = tab.locator(selector).first
        result = {"visible": loc.is_visible()}
        if selector.endswith("svg"):
            result["geometry"] = loc.evaluate("el => [el.getBBox().width, el.getBBox().height]")
        browser.close()
        return result


def setting(root):
    project(root, 1)
    fx.set_config(str(root), palette="ocean", raw={"content": {"recall_questions": False}})
    result = call(root, "validate_book")
    state = scan(root)
    report = audit(root, 1, ["ch-1", "ch-2", "ch-3", "ch-4", "cross"])

    def actual():
        return {
            "recall": rendered(root, "ch-1.html", ".callout.recall"),
            "hidden": ".callout.recall{display:none}"
            in (root / "book/assets/theme.css").read_text(encoding="utf8"),
            "html_palette": (root / "book/index.html")
            .read_text(encoding="utf8")
            .split('data-palette="')[1]
            .split('"')[0],
        }

    old = actual()
    call(root, "build_book")
    return {
        "config": state["config"],
        "validation": result["status"],
        "warnings": result.get("warnings"),
        "before_rebuild": old,
        "simulated_merge": report["status"],
        "after_rebuild": actual(),
    }


def audit_tests(root):
    project(root, 2)
    partial = audit(root, 2, ["ch-1"])
    partial_result = confirm_fixture(root, partial)
    full = audit(root, 2, ["ch-1", "ch-2", "ch-3", "ch-4", "cross"], {})
    path = root / full["report"]
    rep = json.loads(path.read_text(encoding="utf8"))
    return {
        "incomplete_approved_ids": partial_result["ids"],
        "incomplete_scope_verified": partial["scope_verified"],
        "incomplete_has_confirmation": bool(partial.get("confirmation")),
        "blank_finding_scope_verified": full["scope_verified"],
        "stored": rep["findings"],
        "blank_has_confirmation": bool(full.get("confirmation")),
    }


def hierarchy(root):
    fx.make_project(str(root), 2)
    path = root / ".book-state/plan/book-plan.json"
    plan = json.loads(path.read_text(encoding="utf8"))
    seq = plan["chapters"][1]["sections"]
    seq.insert(3, seq.pop())
    write(path, plan)
    draft = root / ".book-state/drafts/L2/ch-2.html"
    raw = draft.read_text(encoding="utf8")
    a, b, c = (
        raw.index(x)
        for x in ('<h3 id="sec-2-2-2">', '<h2 id="sec-2-3">', '<div class="callout summary">')
    )
    write(draft, raw[:a] + raw[b:c] + raw[a:b] + raw[c:])
    brief = call(root, "sync_state", "--plan")
    result = call(root, "build_book")
    validation = call(root, "validate_book")
    html = (root / "book/ch-2.html").read_text(encoding="utf8")
    toc = re.findall(r'data-id="(2\.[0-9.]+)"', html.split("</nav>")[0])
    body = [s.replace("-", ".") for s in re.findall(r'<h[234] id="sec-(2-[0-9-]+)"', html)]
    return {
        "plan_warnings": brief["warnings"],
        "build": result["status"],
        "validation": validation["status"],
        "warnings": validation["warnings"],
        "toc": toc,
        "body": body,
    }


def figure(root):
    project(root, 2)
    draft = root / ".book-state/drafts/L2/ch-3.html"
    raw = draft.read_text(encoding="utf8")
    new, n = re.subn(
        r"(<svg [^>]+>).*?</svg>",
        r'\1<defs><circle id="point" r="8"/></defs></svg>',
        raw,
        flags=re.DOTALL,
    )
    assert n == 1
    write(draft, new)
    result = call(root, "build_book")
    v = call(root, "validate_book")
    return {
        "rendered": rendered(root, "ch-3.html", "#fig-3-3-a svg"),
        "svg_content": "only defs with an unused circle",
        "build": result["status"],
        "validation": v["status"],
        "warnings": v["warnings"],
    }


def confirm_fixture(root, report):
    assert root.parent.parent.resolve() == Path(
        tempfile.gettempdir()
    ).resolve() and root.parent.name.startswith("review140-")
    # Only in a synthetic test book. Use the same isolated hook event as tests/run_tests.py.
    code = report["confirmation"]
    event = {"hook_event_name": "UserPromptSubmit", "cwd": str(root), "prompt": "approve " + code}
    hook = Path(fx.SCRIPTS).parent / "hooks/confirm.py"
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(hook)],
        input=json.dumps(event).encode(),
        check=True,
    )
    return call(root, "sync_state", "--set-audit", "approved", "--confirm", code)["audit"]


def recheck(root):
    project(root, 2)
    first = audit(
        root,
        2,
        ["ch-1", "ch-2", "ch-3", "ch-4", "cross"],
        {
            "type": "clarity",
            "severity": "minor",
            "location": "ch-1.html#sec-1",
            "description": "Lead wording",
            "suggested_fix": "Clarify the introduction",
        },
    )
    decision = confirm_fixture(root, first)
    for cid, old, new in [(1, "ปูคำศัพท์", "อธิบายคำศัพท์"), (4, "เพียงสองตัว", "เพียงสามตัว")]:
        # The second edit represents an independent change made before recheck.
        file = root / f".book-state/drafts/L2/ch-{cid}.html"
        raw = file.read_text(encoding="utf8")
        assert old in raw
        write(file, raw.replace(old, new, 1))
    call(root, "sync_state", "--plan")
    call(root, "build_book")
    call(root, "validate_book")
    a = scan(root)["audit"]
    write(
        root / ".book-state/audits/audit-1.part-recheck.json",
        {
            "mode": "recheck",
            "level": 2,
            "review_id": a["review_id"],
            "results": [{"id": "F1", "resolution": "fixed"}],
            "findings": [],
        },
    )
    end = call(root, "sync_state", "--merge-audit")["audit"]
    state = scan(root)["audit"]
    return {
        "approved": decision["ids"],
        "changed_chapters": [1, 4],
        "stale_before": a["approval"].get("stale"),
        "rechecked": end["recheck"],
        "status": state["status"],
        "parts": state["parts"],
        "scope_verified": state["scope_verified"],
        "stale_after": state.get("stale"),
    }


def verify_package():
    zpath = Path("book-kit-codex-1.4.0.zip")
    if not zpath.exists():
        return None
    with zipfile.ZipFile(zpath) as z:
        files = [p for p in z.namelist() if not p.endswith("/")]
        return {
            "count": len(files),
            "mismatches": [
                p for p in files if not Path(p).exists() or Path(p).read_bytes() != z.read(p)
            ],
            "sha256": hashlib.sha256(zpath.read_bytes()).hexdigest(),
        }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="review140-") as folder:
        base = Path(folder)
        print(
            json.dumps(
                {
                    "package": verify_package(),
                    "chart": chart(base / "charts"),
                    "config": setting(base / "config"),
                    "hierarchy": hierarchy(base / "order"),
                    "figure": figure(base / "diagram"),
                    "audit": audit_tests(base / "audit"),
                    "recheck": recheck(base / "recheck"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
