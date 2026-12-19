"""Independent 1.6.0 audit. Run at project root with python-pptx, python-docx, reportlab,
pypdf, tiktoken and playwright. Set BOOKKIT_BROWSER to an Edge or Chrome executable
or install Playwright Chromium. Redirect UTF-8 output to audit-150.json. Uses the release ZIP and temporary simulated books only.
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

import tiktoken
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.chart.data import BubbleChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from reportlab.pdfgen import canvas


def cmd(root, script, *args):
    p = fx.run(script + ".py", *args, root=str(root))
    if not p.stdout:
        raise RuntimeError(p.stderr)
    return p.returncode, json.loads(p.stdout)


def ok(root, script, *args):
    rc, body = cmd(root, script, *args)
    assert not rc, (script, body)
    return body


def write(path, text):
    fx.write(str(path), text if isinstance(text, str) else json.dumps(text, ensure_ascii=False))


def state(root):
    return ok(root, "scan_sources", "--status")


def new(root, level=2):
    fx.make_project(str(root), level)
    ok(root, "sync_state", "--plan")
    ok(root, "build_book")
    assert ok(root, "validate_book")["status"] == "PASS"
    ok(root, "scan_sources", "--commit")
    return root


def issues(data):
    return [x["code"] for k in ("problems", "errors", "warnings") for x in data.get(k, [])]


def run_audit(root, labels=None, with_finding=True):
    a = state(root)["audit"]
    assert a["review_id"]
    for label in labels or ["ch-1", "ch-2", "ch-3", "ch-4", "cross"]:
        f = {
            "severity": "minor",
            "type": "clarity",
            "location": "ch-2.html#sec-2-1",
            "description": "Clarify heading for average values",
            "suggested_fix": "Use the word summary in the heading",
        }
        data = dict(
            level=2,
            review_id=a["review_id"],
            findings=[f] if with_finding and label == "ch-2" else [],
        )
        write(root / f".book-state/audits/audit-{a['next']}.part-{label}.json", data)
    args = ["--mode", "scope", "--expect", *labels] if labels else ["--mode", "full"]
    return ok(root, "sync_state", "--merge-audit", *args)["audit"]


def simulate_reply(root, code):
    # Test-only hook event on a private fixture, never on any real report.
    assert (
        root.parent.name.startswith("independent160-")
        and root.parent.parent.resolve() == Path(tempfile.gettempdir()).resolve()
    )
    hook = Path(fx.SCRIPTS).parent / "hooks/confirm.py"
    event = {
        "hook_event_name": "UserPromptSubmit",
        "cwd": str(root),
        "prompt": "approve " + code + " F1",
    }
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(hook)],
        input=json.dumps(event).encode(),
        check=True,
    )
    rc, d = cmd(root, "sync_state", "--set-audit", "approved", "--confirm", code)
    return d.get("audit", {}).get("ids", []), issues(d)


def edit2(root):
    path = root / ".book-state/drafts/L2/ch-2.html"
    raw = path.read_text(encoding="utf8")
    assert "160 / 4 = 40" in raw
    assert "2.1 ค่ากลางของข้อมูล" in raw
    raw = raw.replace("2.1 ค่ากลางของข้อมูล", "2.1 สรุปค่ากลางของข้อมูล")
    write(path, raw.replace("160 / 4 = 40", "160 / 4 = 400"))
    ok(root, "build_book")
    assert "160 / 4 = 400" in (root / "book/ch-2.html").read_text(encoding="utf8")
    return ok(root, "validate_book")["status"]


def chapter_case(root):
    new(root)
    a = run_audit(root)
    ids, _ = simulate_reply(root, a["confirmation"])
    assert ids == ["F1"]
    valid = edit2(root)
    scan = state(root)["audit"]
    write(
        root / ".book-state/audits/audit-1.part-recheck.json",
        dict(
            level=2,
            review_id=scan["review_id"],
            mode="recheck",
            results=[dict(id="F1", resolution="fixed")],
            findings=[],
        ),
    )
    rc, y = cmd(root, "sync_state", "--merge-audit")
    after = state(root)["audit"]
    return dict(
        approved_section="2.1",
        other_change="2.2.2: 160 / 4 = 400",
        validation=valid,
        stale_before=scan["approval"].get("stale"),
        merge_exit=rc,
        after={
            k: after.get(k) for k in ("status", "stale", "scope_verified", "parts", "needs_review")
        },
    )


def carry(root):
    new(root)
    run_audit(root)
    p = root / ".book-state/drafts/L2/ch-2.html"
    text = p.read_text(encoding="utf8")
    assert "2.1 ค่ากลางของข้อมูล" in text
    write(p, text.replace("2.1 ค่ากลางของข้อมูล", "2.1 สรุปค่ากลางของข้อมูล"))
    ok(root, "build_book")
    stale = state(root)["audit"]["approval"].get("stale")
    new_report = run_audit(root, ["ch-1", "cross"], False)
    result = json.loads((root / new_report["report"]).read_text(encoding="utf8"))
    decision = (
        simulate_reply(root, new_report["confirmation"]) if "confirmation" in new_report else None
    )
    return dict(
        original_stale=stale,
        reviewed=new_report["parts"],
        verified=new_report["scope_verified"],
        carried=result["findings"],
        code_issued="confirmation" in new_report,
        simulated_decision=decision,
    )


def configuration(root):
    new(root, 1)
    fx.copy_drafts(str(root), 2)
    page = root / "book/index.html"
    initial = page.read_bytes()
    initial_level = state(root)["level"]["book"]
    assert initial_level == 1
    write(root / "book.config.json", '{"content":{"level":1},')
    s = state(root)
    plan_exit, plan = cmd(root, "sync_state", "--plan")
    rc, b = cmd(root, "build_book")
    vr, v = cmd(root, "validate_book")
    return dict(
        initial_level=initial_level,
        config_issues=s["config"].get("issues"),
        plan_problems=issues(plan),
        build_errors=issues(b),
        plan_exit=plan_exit,
        build_exit=rc,
        validation=v["status"],
        issues=issues(v),
        output_changed=page.read_bytes() != initial,
        actual_level=state(root)["level"]["book"],
        review_id=bool(state(root)["audit"]["review_id"]),
    )


def office(root):
    root.mkdir()
    ok(root, "init_project")
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    chart = BubbleChartData()
    series = chart.add_series("Study time / scores / students")
    series.add_data_point(2, 65, 8421)
    series.add_data_point(5, 90, 1763)
    slide.shapes.add_chart(XL_CHART_TYPE.BUBBLE, Inches(1), Inches(1), Inches(6), Inches(5), chart)
    path = root / "sources/1 bubbles.pptx"
    prs.save(path)
    with zipfile.ZipFile(path) as z:
        xml = z.read("ppt/charts/chart1.xml")
        assert b"bubbleSize" in xml and b"8421" in xml and b"1763" in xml
    doc = Document()
    style = doc.styles.add_style("Power", WD_STYLE_TYPE.CHARACTER)
    style.font.superscript = True
    p = doc.add_paragraph("10")
    p.add_run("2", style="Power")
    p.add_run(" = 100")
    p = doc.add_paragraph("10")
    p.add_run("2").font.superscript = True
    p.add_run(" = 100")
    doc.save(root / "sources/2 powers.docx")
    data = ok(root, "extract_office", "--all")
    s = state(root)
    out = {}
    for x in data["extracted"]:
        md = (root / x["cache"]).read_text(encoding="utf8")
        out[Path(x["path"]).suffix] = dict(stats=x["stats"], body=md.split("\n", 1)[1].strip())
    out.update(failed=data["failed"], unread=s.get("unread_visuals"))
    return out


def pdf(root):
    root.mkdir()
    ok(root, "init_project")
    source = "sources/1 notes.pdf"
    pdf = canvas.Canvas(str(root / source))
    for i in range(1, 24):
        if i != 12:
            pdf.drawString(72, 720, f"Unique lesson number {i}")
        pdf.showPage()
    pdf.save()
    x = ok(root, "pdf_pages", source, "--start", "1", "--end", "20")
    y = ok(root, "pdf_pages", source, "--start", "21", "--end", "40")
    z = x["pages"] + y["pages"]
    assert x["count"] == 23 and len(z) == 23
    return dict(
        total=x["count"],
        next=x["next"],
        empty=[p["loc"] for p in z if p["no_text"]],
        last=z[-1]["text"],
    )


def ui(root):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("BOOKKIT_BROWSER") or None)
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, reduced_motion="reduce", offline=True
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((kit / "preview/level-2/ch-2.html").as_uri())
        button = page.locator("#toc-open")
        closed = button.get_attribute("aria-expanded") == "false"
        hidden = []
        for i in range(1, 16):
            page.keyboard.press("Tab")
            key, toc, right = page.evaluate(
                "() => {const e=document.activeElement;return [e.id||e.getAttribute('href')||e.tagName, !!e.closest('#toc'), Math.round(e.getBoundingClientRect().right)]}"
            )
            if toc and right <= 0 and button.get_attribute("aria-expanded") == "false":
                hidden.append([i, key, right])
        button.click()
        opened = button.get_attribute("aria-expanded") == "true"
        page.keyboard.press("Escape")
        escape = (
            button.get_attribute("aria-expanded") == "false"
            and page.evaluate("document.activeElement.id") == "toc-open"
        )
        overflow = []
        total = 0
        for width in [320, 390, 1280]:
            page.set_viewport_size(dict(width=width, height=844))
            for scheme in ["light", "dark"]:
                page.emulate_media(color_scheme=scheme)
                for path in sorted((kit / "preview").glob("level-*/*.html")):
                    page.goto(path.as_uri())
                    page.evaluate("document.fonts.ready")
                    extra = page.evaluate("document.documentElement.scrollWidth-innerWidth")
                    total += 1
                    if extra > 1:
                        overflow.append([width, scheme, str(path.relative_to(kit)), extra])
        browser.close()
        return dict(
            closed=closed,
            hidden_focus_count=len(hidden),
            first_hidden=hidden[:3],
            opened=opened,
            escape=escape,
            pages_checked=total,
            overflow=overflow,
            errors=errors,
        )


def tokens(root):
    root.mkdir()
    ok(root, "init_project")
    enc = tiktoken.get_encoding("o200k_base")

    def measure(book):
        s = state(book)
        if "root" in s:
            s["root"] = "<book>"
        return dict(
            tokens=len(enc.encode(json.dumps(s, ensure_ascii=False, indent=2))),
            extract_count=len(s.get("extract", [])),
        )

    results = {}
    for i in range(1, 501):
        write(root / f"sources/{i} บทเรียน.md", f"เนื้อหาบทที่ {i}")
        if i in (10, 100, 500):
            results[str(i)] = measure(root)

    def count(page):
        return len(enc.encode(json.dumps(dict(page, root="<book>"), ensure_ascii=False)))

    summary = ok(root, "scan_sources", "--status", "--limit", "0")
    results["summary_500"] = count(summary)
    batches = []
    items = []
    cursor = None
    while True:
        args = ["--cursor", cursor] if cursor else []
        page = ok(root, "scan_sources", "--status", "--limit", "25", *args)
        items.extend(page["extract"])
        batches.append(count(page))
        cursor = page["page"]["next_cursor"]
        if not cursor:
            break
    assert items == state(root)["extract"] and len(items) == 500 and len(batches) == 20
    results["pages_500"] = dict(
        count=len(batches),
        first=batches[0],
        peak=max(batches),
        total=sum(batches),
        entries_verified=len(items),
    )
    book = new(root / "demo")
    results["unchanged"] = measure(book)
    with (book / "sources/ch4/4 normal.md").open("a", encoding="utf8") as f:
        f.write("\nเพิ่มข้อความ")
    results["one_change"] = measure(book)
    return results


def supplement(root):
    new(root)
    path = root / ".book-state/drafts/L2/ch-2.html"
    content, n = re.subn(
        r'<div data-supplement="S-2\.2\.2\.1-a">.*?</div>',
        '<p>สำหรับกลุ่มตัวอย่าง ให้ใช้ตัวหาร n − 1 ในการคำนวณความแปรปรวน</p><div data-supplement="S-2.2.2.1-a"></div>',
        path.read_text("utf8"),
        flags=re.DOTALL,
    )
    assert n == 1
    write(path, content)
    rc, b = cmd(root, "build_book")
    vc, d = cmd(root, "validate_book")
    page = (root / "book/ch-2.html").read_text(encoding="utf8")
    return dict(
        published_empty='<div data-supplement="S-2.2.2.1-a"></div>' in page,
        empty_supplement="S-2.2.2.1-a",
        build_exit=rc,
        build_errors=issues(b),
        validation=d.get("status"),
        validate_exit=vc,
        issues=issues(d),
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="independent160-") as temp:
        base = Path(temp)
        kit = base / "release"
        filename = Path("book-kit-codex-1.6.0.zip")
        with zipfile.ZipFile(filename) as z:
            count = len(z.namelist())
            assert all(Path(k).read_bytes() == z.read(k) for k in z.namelist())
            z.extractall(kit)
        sys.path.insert(0, str(kit / "tests"))
        import make_fixture as fx

        data = dict(
            files_compared=count, zip_sha256=hashlib.sha256(filename.read_bytes()).hexdigest()
        )
        for case in (chapter_case, carry, configuration, office, pdf, ui, tokens, supplement):
            data[case.__name__] = case(base / case.__name__)
        assert data["chapter_case"]["after"]["needs_review"] == ["ch-2", "cross"]
        assert not data["carry"]["code_issued"] and data["carry"]["carried"][0]["stale_evidence"]
        assert (
            not data["configuration"]["output_changed"]
            and data["configuration"]["actual_level"] == 1
            and not data["configuration"]["review_id"]
        )
        assert all(
            "config.unreadable" in data["configuration"][field]
            for field in ["plan_problems", "build_errors", "issues"]
        )
        assert (
            not data["office"]["failed"] and data["office"][".docx"]["body"].count("10² = 100") == 2
        )
        assert all(f"bubbleSize={size}" in data["office"][".pptx"]["body"] for size in (8421, 1763))
        assert data["pdf"]["empty"] == ["p.12"] and data["pdf"]["next"] == 21
        assert (
            "supplement.text_empty" in data["supplement"]["build_errors"]
            and not data["supplement"]["published_empty"]
        )
        assert not any(data["ui"][key] for key in ["hidden_focus_count", "overflow", "errors"])
        assert data["ui"]["opened"] and data["ui"]["escape"] and data["ui"]["pages_checked"] == 60
        print(json.dumps(data, indent=2, ensure_ascii=False))
