"""Independent 1.7.0 audit. Run from the project root with python-pptx, python-docx,
tiktoken and playwright. Set BOOKKIT_BROWSER to an Edge or Chrome executable
or install Playwright Chromium. Redirect UTF-8 output to retest-170.json. Uses the release ZIP and temporary simulated books only.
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
from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches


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
            level=2, review_id=a["review_id"], findings=[f] if with_finding and label == "ch-2" else []
        )
        write(root / f".book-state/audits/audit-{a['next']}.part-{label}.json", data)
    args = ["--mode", "scope", "--expect", *labels] if labels else ["--mode", "full"]
    return ok(root, "sync_state", "--merge-audit", *args)["audit"]


def simulate_reply(root, code):
    # Test-only hook event on a private fixture, never on any real report.
    assert (
        root.parent.name.startswith("retest170-")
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


def config_shape(root):
    new(root, 1)
    fx.copy_drafts(str(root), 2)
    old = (root / "book/index.html").read_bytes()
    path = root / "book.config.json"
    cfg = json.loads(path.read_text("utf8"))
    cfg["content"] = [cfg["content"]]
    write(path, cfg)
    s = state(root)
    pr, plan = cmd(root, "sync_state", "--plan")
    br, build = cmd(root, "build_book")
    vr, v = cmd(root, "validate_book")
    latest = state(root)
    return dict(
        input_content=cfg["content"],
        detected_level=s["config"]["level"],
        config_issues=s["config"].get("issues"),
        plan_exit=pr,
        build_exit=br,
        build_issues=issues(build),
        validation=v["status"],
        issues=issues(v),
        before=1,
        changed=old != (root / "book/index.html").read_bytes(),
        after=latest["level"]["book"],
        review_id=bool(latest["audit"]["review_id"]),
    )


def case_paths(root):
    root.mkdir()
    ok(root, "init_project")
    for k, s in [("A/Notes.md", "ค่าเฉลี่ย"), ("B/notes.md", "การกระจาย")]:
        write(root / "sources/ch2" / k, s)
    s = state(root)
    items = s["extract"]
    assert len(items) == 2
    first, second = [root / x["extraction"] for x in items]
    write(first, "first note")
    collision = second.exists() and first.samefile(second)
    write(second, "second note")
    return dict(
        assigned=[[x["path"], x["extraction"]] for x in items],
        same_file=collision,
        first_after_second_write=first.read_text("utf8"),
    )


def batch(root):
    new(root)
    fx.set_config(str(root), raw={"audit": {"max_fix_batches": 1}})
    ok(root, "sync_state", "--plan")
    ok(root, "build_book")
    a = run_audit(root)
    assert simulate_reply(root, a["confirmation"])[0] == ["F1"]
    scan = state(root)["audit"]
    write(
        root / ".book-state/audits/audit-1.part-recheck.json",
        dict(
            level=2,
            review_id=scan["review_id"],
            mode="recheck",
            results=[dict(id="F1", resolution="still_open")],
            findings=[],
        ),
    )
    b = ok(root, "sync_state", "--merge-audit")["audit"]
    approval = state(root)["audit"]["approval"]
    again = simulate_reply(root, b["confirmation"]) if b.get("confirmation") else None
    return dict(
        reason=approval.get("reason"),
        batches=approval["batches"],
        maximum=approval["max_batches"],
        status=b["status"],
        merge_code=bool(b.get("confirmation")),
        scan_code=bool(approval.get("code")),
        retry=again,
    )


def office(root):
    root.mkdir()
    ok(root, "init_project")
    doc = Document()
    table = doc.add_table(rows=3, cols=3)
    for i, row in enumerate([["Group", "Pre", "Post"], ["65", "67", "8"], ["52", "44", "9"]]):
        for j, val in enumerate(row):
            table.cell(i, j).text = val
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Exam /100"
    table.cell(0, 2).text = "Bonus /10"
    doc.save(root / "sources/1 merged.docx")
    with zipfile.ZipFile(root / "sources/1 merged.docx") as z:
        assert b'w:gridSpan w:val="2"' in z.read("word/document.xml")
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["A", "B"]
    data.add_series("Retention", [0.68, 0.91], number_format="0%")
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(5), data
    ).chart
    for axis, title in [(chart.value_axis, "Passed (%)"), (chart.category_axis, "Semester")]:
        axis.has_title = True
        axis.axis_title.text_frame.text = title
    chart.value_axis.tick_labels.number_format = "0%"
    path = root / "sources/2 scores.pptx"
    prs.save(path)
    with zipfile.ZipFile(path) as z:
        xml = z.read("ppt/charts/chart1.xml")
        assert all(word in xml for word in (b"Passed (%)", b"Semester", b"0%"))
    x = ok(root, "extract_office", "--all")
    out = dict(failed=x["failed"], unread=state(root).get("unread_visuals"))
    for item in x["extracted"]:
        out[Path(item["path"]).suffix] = (
            (root / item["cache"]).read_text("utf8").split("\n", 1)[1].strip()
        )
    return out


def ui(root):
    new(root)
    draft = root / ".book-state/drafts/L2/ch-3.html"
    raw, n = re.subn(
        r"(<svg [^>]+>).*?(</svg>)",
        r'\1<g display="none"><circle cx="100" cy="100" r="40"/></g>\2',
        draft.read_text("utf8"),
        count=1,
        flags=re.S,
    )
    assert n == 1
    write(draft, raw)
    rc, b = cmd(root, "build_book")
    v, d = cmd(root, "validate_book")
    fig = dict(build_exit=rc, build_issues=issues(b), validation=d["status"], issues=issues(d))
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("BOOKKIT_BROWSER") or None)
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, reduced_motion="reduce", offline=True
        )
        page.goto((root / "book/ch-3.html").as_uri())
        if not rc:
            fig["browser"] = page.locator("#fig-3-3-a svg").evaluate(
                """svg=>({primitives:svg.querySelectorAll('path,text,line,rect,circle,ellipse,polygon,polyline').length,geometry:svg.getBBox().width,parentDisplay:getComputedStyle(svg.querySelector('g')).display})"""
            )
        page.goto((kit / "preview/level-2/ch-3.html").as_uri())
        page.evaluate("document.fonts.ready")
        toc = page.locator("#toc-open")
        toc.click()
        page.locator("#toc-filter").focus()
        focused = []
        for i in range(1, 65):
            page.keyboard.press("Tab")
            result = page.evaluate(
                """() => {let e=document.activeElement, r=e.getBoundingClientRect(),top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2); return {tag:e.id||e.getAttribute("href")||e.tagName, under:!!e.closest("main,footer"),cover:top?.closest('#toc')?'toc':top?.closest('.scrim')?'scrim':null,open:document.getElementById('toc-open').getAttribute('aria-expanded')}}"""
            )
            if result["under"] and result["open"] == "true" and result["cover"]:
                focused.append([i, result])
        page.keyboard.press("Escape")
        keyboard = dict(
            focus_behind_drawer=len(focused),
            examples=focused[:2],
            escaped=toc.get_attribute("aria-expanded") == "false",
        )
        page.goto((kit / "preview/level-1/ch-2.html").as_uri())
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        for i in range(18):
            page.mouse.move(286, 702)
            page.mouse.wheel(0, 410)
            page.wait_for_timeout(80)
        page.wait_for_timeout(250)
        marks = []
        for lvl in [1, 2]:
            page.goto((kit / f"preview/level-{lvl}/index.html").as_uri())
            marks.append(
                dict(
                    level=lvl,
                    chapter2=page.locator('.agenda-ch[data-id="2"] .agenda-progress').inner_text(),
                    read_count=page.locator('.agenda-ch[data-id="2"] .agenda-secs a.read').count(),
                    resume=page.locator("#resume-link").get_attribute("href") if page.locator("#resume-link").is_visible() else None,
                )
            )
        browser.close()
    return dict(hidden_figure=fig, keyboard=keyboard, progress_after_only_reading_L1=marks)


def scan_volume(root):
    root.mkdir()
    ok(root, "init_project")
    enc = tiktoken.get_encoding("o200k_base")

    def measure():
        s = ok(root, "scan_sources", "--status", "--limit", "0")
        s["root"] = "<book>"
        return dict(
            tokens=len(enc.encode(json.dumps(s, ensure_ascii=False))),
            summary=s["summary"],
            state_renames=len(s.get("state", {}).get("renames", [])),
            renames=len(s["diff"].get("renamed", [])),
            pending=s["page"]["total_pending"],
        )

    for i in range(500):
        rel = f"sources/ch2/lesson {i}.md"
        write(root / rel, fx.source_text(rel, 1))
    initial = measure()
    for entry in state(root)["extract"]:
        write(root / entry["extraction"], fx.extraction_text(entry["path"], "2", 1, ""))
    ok(root, "scan_sources", "--commit")
    before = measure()
    assert before["pending"] == 0
    (root / "sources/ch2").rename(root / "sources/ch3")
    renamed = measure()
    moves = []
    sizes = []
    cursor = None
    while True:
        page = ok(
            root,
            "scan_sources",
            "--status",
            "--changes",
            "--limit",
            "25",
            *(["--cursor", cursor] if cursor else []),
        )
        moves.extend(page["changes"])
        sizes.append(len(enc.encode(json.dumps(page, ensure_ascii=False))))
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(moves) == 500 and len(sizes) == 20
    assert {(m["from"], m["to"]) for m in moves} == {
        (f"sources/ch2/lesson {i}.md", f"sources/ch3/lesson {i}.md") for i in range(500)
    }
    assert all(m["origin"] == "both" for m in moves)
    sync = ok(root, "sync_state", "--sources", "--summary")
    assert sync["remapped_count"] == 500 and not state(root)["extract"]
    return dict(
        initial=initial,
        before_move=before,
        renamed=renamed,
        entries=len(moves),
        pages=len(sizes),
        max_page_tokens=max(sizes),
        total_page_tokens=sum(sizes),
        remapped=sync["remapped_count"],
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="retest170-") as temp:
        base = Path(temp)
        kit = base / "release"
        filename = Path("book-kit-codex-1.7.0.zip")
        with zipfile.ZipFile(filename) as z:
            count = len(z.namelist())
            assert all(Path(k).read_bytes() == z.read(k) for k in z.namelist())
            z.extractall(kit)
        sys.path.insert(0, str(kit / "tests"))
        import make_fixture as fx

        data = dict(files_checked=count, zip_sha256=hashlib.sha256(filename.read_bytes()).hexdigest())
        for case in (config_shape, case_paths, batch, office, ui, scan_volume):
            data[case.__name__] = case(base / case.__name__)
        assert (
            not data["case_paths"]["same_file"]
            and data["case_paths"]["first_after_second_write"] == "first note"
        )
        cfg = data["config_shape"]
        assert (
            cfg["plan_exit"]
            and cfg["build_exit"]
            and cfg["validation"] == "FAIL"
            and not cfg["changed"]
            and not cfg["review_id"]
        )
        assert (
            not data["batch"]["merge_code"]
            and not data["batch"]["scan_code"]
            and data["batch"]["reason"] == "audit.batches"
        )
        assert "[merged left] | Bonus /10" in data["office"][".docx"]
        assert all(
            x in data["office"][".pptx"]
            for x in ("Passed (%)", "Semester", "format=0%", "A=0.68, B=0.91")
        )
        assert "supplement.figure_empty" in data["ui"]["hidden_figure"]["build_issues"]
        assert not data["ui"]["keyboard"]["focus_behind_drawer"]
        marks = data["ui"]["progress_after_only_reading_L1"]
        # Empty chapters intentionally omit the numeric label. Inspect the actual read marks.
        assert marks[0]["read_count"] == 6 and marks[0]["resume"], marks
        assert marks[1]["read_count"] == 0 and not marks[1]["resume"], marks
        print(json.dumps(data, indent=2, ensure_ascii=False))
