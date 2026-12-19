"""Regression cases for the 1.6.0 review. Use temporary fixtures only."""

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET


def locations(t):
    root = t.project("v170-case")
    for src in ["A/Notes.md", "B/notes.md", "C/NOTES.md"]:
        rel = "sources/ch2/" + src
        t.write(Path(root, rel), t.source_text(rel, 1))
    entries = t.scan(root)["extract"]
    names = [entry["extraction"] for entry in entries]
    t.check(
        "F1: reserve three distinct note paths regardless of case",
        len(set(name.casefold() for name in names)) == 3,
        names,
    )
    cursor = None
    for entry in entries:
        args = ["--cursor", cursor] if cursor else []
        page = t.J(t.run("scan_sources.py", "--status", "--limit", "1", *args, root=root))
        assert page["extract"] == [entry], page
        cursor = page["page"]["next_cursor"]
        t.write(Path(root, entry["extraction"]), t.extraction_text(entry["path"], "2", 1, ""))
    t.check(
        "F1: names are stable across pages and all notes survive",
        not cursor
        and not t.scan(root)["extract"]
        and all(entry["path"] in t.read(Path(root, entry["extraction"])) for entry in entries),
    )
    t.run("scan_sources.py", "--commit", root=root)
    for src in ["A", "B", "C"]:
        Path(root, "sources/ch2", src).rename(Path(root, "sources/ch2", "new" + src))

    def changes(cursor=None):
        return t.run(
            "scan_sources.py",
            "--status",
            "--changes",
            "--limit",
            "2",
            *(["--cursor", cursor] if cursor else []),
            root=root,
        )

    page = t.J(t.run("scan_sources.py", "--status", "--limit", "0", root=root))
    t.check(
        "F8: count moves without repeating paths",
        page["change_review"]["total"] == 3
        and page["summary"]["renamed"] == page["state"]["renames_count"] == 3
        and "renamed" not in page["diff"]
        and "renames" not in page["state"]
        and not page["audit"]["review_id"],
    )
    a = t.J(changes())
    b = t.J(changes(a["next_cursor"]))
    moves = a["changes"] + b["changes"]
    t.check(
        "F8: all moves accessible once, with both sources",
        len(moves) == 3
        and {m["from"] for m in moves} == {e["path"] for e in entries}
        and not b["next_cursor"]
        and all(m["origin"] == "both" for m in moves),
    )
    target = Path(root, moves[-1]["to"])
    target.unlink()
    bad = changes(a["next_cursor"])
    t.check(
        "F8: changing the move list invalidates cursors",
        bad.returncode and "scan.cursor" in t.codes(t.J(bad)),
    )
    a = t.J(changes())
    b = t.J(changes(a["next_cursor"]))
    t.check(
        "F8: removed source and stale extraction stay reviewable",
        {m["kind"] for m in a["changes"] + b["changes"]} == {"removed", "stale", "rename"},
    )
    rc, report = t.sync(root, "--sources", "--summary")
    t.check(
        "F8: compact sync reports counts without changing behavior",
        not rc
        and report["remapped_count"] == 2
        and report["removedExtractions_count"] == 1
        and not t.scan(root)["extract"],
        report,
    )


def guardrails(t):
    import kitlib

    root = t.project("v170-config", 1)
    t.copy_drafts(root, 2)
    assert not t.build(root)[0]
    page = Path(root, "book/index.html")
    prior = page.read_bytes()
    file = Path(root, "book.config.json")
    cfg = json.loads(t.read(file))
    for field, bad in [
        ("content", [cfg["content"]]),
        ("ui", {"features": None}),
        ("audit", 42),
        ("book", "bad"),
        ("pipeline", False),
    ]:
        t.write(file, json.dumps(dict(cfg, **{field: bad})))
        rc, build = t.build(root)
        t.check(
            "F2: invalid section blocked before publishing " + field,
            rc and "config.section" in t.codes(build, "errors") and prior == page.read_bytes(),
        )
    t.check(
        "F2: bad sections block planning, validation, scan and commit",
        "config.section" in t.codes(t.sync(root, "--plan")[1])
        and "config.section" in t.codes(t.validate(root)[1])
        and t.scan(root)["config"]["blocked"]
        and t.run("scan_sources.py", "--commit", root=root).returncode,
    )
    root = t.project("v170-batch")
    t.set_config(root, raw={"audit": {"max_fix_batches": 1}})
    assert not t.build(root)[0] and not t.audit_with_finding(root)[0]
    assert not t.approve(root)[0]
    t.check("F5: resume remains possible within the final authorized batch", not t.approve(root)[0])
    rc, b = t.recheck(root, 1, "still_open")
    approval = t.scan(root)["audit"]["approval"]
    t.check(
        "F5: no unusable approval after the final batch",
        not rc
        and "confirmation" not in b["audit"]
        and b["audit"]["approval"]["reason"] == approval["reason"] == "audit.batches"
        and "code" not in approval,
    )
    folder = Path(root, ".book-state/audits")
    code = kitlib.approval_code(json.loads(t.read(folder / "audit-1.json")))
    t.user_event(root, "approve " + code)
    t.check(
        "F5: neither hook nor CLI can authorize another batch",
        not (folder / "confirmation.json").exists()
        and "audit.batches" in t.codes(t.sync(root, "--set-audit", "approved", "--confirm", code)[1]),
    )


def office(t):
    import kitlib
    import extract_office as reader

    root = t.project("v170-office")

    def cell(text, props=""):
        return f"<w:tc><w:tcPr>{props}</w:tcPr><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"

    table = "<w:tbl><w:tr>" + cell("Exam", '<w:gridSpan w:val="2"/>') + cell("Bonus") + "</w:tr>"
    table += "<w:tr>" + cell("65", '<w:vMerge w:val="restart"/>') + cell("67") + cell("8") + "</w:tr>"
    table += "<w:tr>" + cell("", "<w:vMerge/>") + cell("44") + cell("9") + "</w:tr></w:tbl>"
    t.tiny_docx(Path(root, "sources/ch2/2.7 grades.docx"), table)
    result = t.J(t.run("extract_office.py", "--all", root=root))["extracted"][0]
    md = t.read(Path(root, result["cache"]))
    t.check(
        "F3: gridSpan keeps bonus above the third column",
        "| Exam [spans 2 columns] | [merged left] | Bonus |" in md,
        md,
    )
    t.check(
        "F3: vertical continuation is distinct from a blank cell",
        "65 [starts vertical merge]" in md
        and "| [merged above] | 44 | 9 |" in md
        and kitlib.office_recovered(result["stats"], 6) > 0,
    )

    class Chart:
        def __init__(self):
            self.zip = self

        def read(self, part):
            return b"""<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"
              xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
              <c:valAx><c:title><a:t>Passed (%)</a:t></c:title><c:numFmt formatCode="0%"/></c:valAx>
              <c:catAx><c:title><a:t>Semester</a:t></c:title></c:catAx>
              <c:ser><c:val><c:numLit><c:formatCode>0.0%</c:formatCode>
              <c:pt idx="0"><c:v>0.68</c:v></c:pt></c:numLit></c:val></c:ser></c:chart>"""

        def xml(self, part):
            return ET.fromstring(self.read(part))

    stats = dict.fromkeys(reader.STAT_KEYS, 0)
    out = "\n".join(reader.chart_lines(Chart(), "chart", stats))
    t.check(
        "F4: chart axes, units, formats and raw data survive",
        all(s in out for s in ["Passed (%)", "Semester", "format=0%", "y=0.0%", "#1=0.68"]),
        out,
    )
    t.check(
        "F4: refresh older chart notes only when needed",
        kitlib.office_recovered(stats, 6) > 0 and not kitlib.office_recovered({"charts": 1}, 6),
    )


def svg(t):
    root = t.project("v170-svg")
    draft = t.draft(root, "3")
    raw = t.read(draft)
    for label, inner, visible in [
        ("hidden group", '<g display="none"><circle r="7"/></g>', False),
        ("zero opacity", '<g opacity="0"><circle r="7"/></g>', False),
        ("invisible text", '<text visibility="hidden">A</text>', False),
        (
            "hidden reference",
            '<defs><circle id="dot" r="8"/></defs><use href="#dot" display="none"/>',
            False,
        ),
        ("visible sibling", '<g display="none"><circle r="7"/></g><rect width="8" height="6"/>', True),
    ]:
        t.write(draft, re.sub(r"(<svg\b[^>]*>).*?</svg>", r"\1" + inner + "</svg>", raw, flags=re.S))
        rc, result = t.build(root)
        t.check(
            "F6: " + label,
            rc == 0 if visible else rc and "supplement.figure_empty" in t.codes(result, "errors"),
            result,
        )


def browser_tests(t, browser):
    urls = {}
    for level in (1, 2):
        root = t.project("v170-browser-" + str(level), level)
        assert not t.build(root)[0]
        urls[level] = Path(root, "book/index.html").resolve().as_uri()
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, reduced_motion="reduce", offline=True
    )
    pg = ctx.new_page()
    pg.goto(urls[1])
    pg.click("#toc-open")
    t.check(
        "F7: focus enters drawer",
        pg.evaluate("document.activeElement.id === 'toc-filter' && document.querySelector('main').inert"),
    )
    for key in ("Tab", "Shift+Tab"):
        lost = []
        for _ in range(32):
            pg.keyboard.press(key)
            if not pg.evaluate("document.activeElement.matches('#toc-open, #toc *')"):
                lost.append(pg.evaluate("document.activeElement.tagName"))
        t.check("F7: no focus behind overlay on " + key, not lost, lost)
    pg.keyboard.press("Escape")
    t.check(
        "F7: Escape restores the page",
        pg.evaluate("!document.querySelector('main').inert && document.activeElement.id==='toc-open'"),
    )
    pg.click("#toc-open")
    pg.set_viewport_size({"width": 1280, "height": 844})
    pg.wait_for_function("!document.querySelector('main').inert")
    t.check(
        "F7: desktop resize restores the toolbar and document",
        not pg.locator("#theme-toggle").evaluate("e=>e.inert"),
    )
    pg.evaluate("""() => {
        localStorage.clear();
        const key='hbk:'+window.BOOK.slug+':';
        localStorage.setItem(key+'read',JSON.stringify(['2.1']));
        localStorage.setItem(key+'last',JSON.stringify({id:'2.1',href:'ch-2.html#sec-2-1'}));
        localStorage.setItem(key+'theme',JSON.stringify('dark'));
    }""")
    pg.reload()

    def status():
        return pg.locator(".agenda-secs a.read").count(), pg.locator("#resume-link").is_visible()

    t.check("Levels: import old progress once into the first edition", status() == (1, True))
    pg.goto(urls[2])
    t.check(
        "Levels: independent read marks and resume, shared theme",
        status() == (0, False) and pg.locator("html").get_attribute("data-theme") == "dark",
    )
    pg.evaluate("""() => {
        const key='hbk:'+window.BOOK.slug+':L2:';
        localStorage.setItem(key+'read',JSON.stringify(['2.1','2.2']));
    }""")
    pg.reload()
    assert status() == (2, False)
    pg.goto(urls[1])
    assert status() == (1, True)
    pg.once("dialog", lambda d: d.accept())
    pg.click("#appearance-open")
    pg.click("#reset-progress")
    pg.reload()
    t.check("Levels: reset does not resurrect shared marks", status() == (0, False))
    pg.goto(urls[2])
    t.check("Levels: resetting L1 leaves L2 intact", status() == (2, False))
    ctx.close()
