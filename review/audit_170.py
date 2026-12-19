"""Independent 1.7.0 audit. Run at project root with python-pptx, python-docx, tiktoken and playwright. Set BOOKKIT_BROWSER to an Edge or Chrome executable
or install Playwright Chromium. Redirect UTF-8 output to audit-170.json. Uses the release ZIP and temporary simulated books only.
"""

import hashlib
import json
import os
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


def context(root):
    root.mkdir()
    ok(root, "init_project")
    path = root / "sources/ch2/2 data.md"
    text = "| จุด | ระยะทาง (เมตร) |\n|---|---|\n| A | 12 |\n| B | 4 |\n\nบทต่อไปคือพื้นที่\n"
    write(path, text)
    entry = state(root)["extract"][0]
    notes = root / entry["extraction"]

    def extract(e, unit):
        write(
            notes,
            f"""---
source: {e["path"]}
read_id: {e["read_id"]}
chapter: "2"
---

# Units
## U1 [l.1-2] (important) หน่วยวัด
- teaches: ตารางรายงานระยะทางเป็น{unit}
## U2 [l.3] (important) ระยะทาง A
- teaches: จุด A อยู่ห่าง 12 เมตร
## U3 [l.4] (important) ระยะทาง B
- teaches: จุด B อยู่ห่าง 4 เมตร
## U4 [l.6] (important) บทถัดไป
- teaches: บทถัดไปจะเรียนเรื่องพื้นที่
""",
        )

    extract(entry, "เมตร")
    ok(root, "sync_state", "--stamp")
    ok(root, "scan_sources", "--commit")
    write(path, text.replace("(เมตร)", "(เซนติเมตร)"))
    change = state(root)["extract"][0]
    result = dict(
        read_ranges=change.get("read_ranges"),
        keep=change.get("keep"),
        new_header=path.read_text("utf8").splitlines()[0],
    )
    if {2, 3}.issubset({x["unit"] for x in change.get("keep", [])}):
        extract(change, "เซนติเมตร")
        rc, b = cmd(root, "sync_state", "--stamp")
        result.update(
            stamp_exit=rc,
            issues=issues(b),
            remaining=len(state(root)["extract"]),
            retained="จุด A อยู่ห่าง 12 เมตร" in notes.read_text("utf8"),
        )
    return result


def moves(root):
    new(root)
    old = root / "sources/ch4/4 normal.md"
    old.rename(root / "sources/ch4/4 normal revised.md")
    reviewed = ok(root, "scan_sources", "--status", "--changes", "--limit", "25")
    src = root / "sources/ch1/1 intro.md"
    note = root / ".book-state/extractions/ch1/1-intro.md"
    assert note.exists()
    src.rename(root / "staging-intro.md")
    rc, b = cmd(root, "sync_state", "--sources", "--summary")
    return dict(
        reviewed=reviewed["changes"],
        exit=rc,
        issues=issues(b),
        removed=b.get("removedExtractions_count"),
        unreviewed_note_preserved=note.exists(),
        source_preserved=(root / "staging-intro.md").exists(),
    )


def office(root):
    root.mkdir()
    ok(root, "init_project")
    doc = Document()
    p = doc.add_paragraph("Average = ")
    p.add_run("400").font.hidden = True
    p.add_run("40")
    p = doc.add_paragraph("Total = ")
    p.add_run("90").font.strike = True
    p.add_run(" 45")
    doc.save(root / "sources/1 teacher.docx")
    with zipfile.ZipFile(root / "sources/1 teacher.docx") as z:
        xml = z.read("word/document.xml")
        assert b"w:vanish" in xml and b"w:strike" in xml
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    series = CategoryChartData()
    series.categories = ["A", "B"]
    series.add_series("scores", [0.52, 0.89], number_format="0%")
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(5), series
    ).chart
    chart.value_axis.has_title = True
    chart.value_axis.axis_title.text_frame.text = "Pass rate (%)"
    chart.value_axis.tick_labels.number_format = "0%"
    prs.save(root / "sources/2 score.pptx")
    out = ok(root, "extract_office", "--all")
    result = dict(failed=out["failed"], unread=state(root).get("unread_visuals"))
    for x in out["extracted"]:
        result[Path(x["path"]).suffix] = (root / x["cache"]).read_text("utf8").split("\n", 1)[1].strip()
    return result


def readers(root):
    books = []
    for n, title in enumerate(["C++", "C#"]):
        folder = root / str(n)
        fx.make_project(str(folder), 2)
        fx.set_config(str(folder), title=title)
        ok(folder, "sync_state", "--plan")
        build = ok(folder, "build_book")
        books.append(dict(title=title, slug=build["slug"]))
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("BOOKKIT_BROWSER") or None)
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, reduced_motion="reduce", offline=True
        )
        page.goto((root / "0/book/ch-2.html").as_uri())
        page.evaluate("document.fonts.ready")
        for i in range(19):
            page.mouse.move(286, 702)
            page.mouse.wheel(0, 410)
            page.wait_for_timeout(90)
        page.wait_for_timeout(350)
        for n, b in enumerate(books):
            page.goto((root / str(n) / "book/index.html").as_uri())
            b.update(
                read=page.locator(".agenda-secs a.read").count(),
                resume=page.locator("#resume-link").is_visible(),
                actual_title=page.title(),
            )
        browser.close()
    return books


def tabs(root):
    new(root)
    base = (root / "book").as_uri()
    outcomes = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=os.getenv("BOOKKIT_BROWSER") or None)
        for careful in (False, True):
            for step in range(4):
                ctx = br.new_context(
                    viewport={"width": 1360, "height": 880}, reduced_motion="reduce", offline=True
                )
                first = ctx.new_page()
                first.goto(base + "/ch-3.html")
                first.evaluate("localStorage.clear()")
                first.goto(base + "/ch-2.html")
                second = ctx.new_page()
                second.goto(base + "/ch-4.html")

                def scroll(page):
                    if careful:
                        page.bring_to_front()
                        page.evaluate("document.fonts.ready")
                        page.evaluate(
                            "() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1))))"
                        )
                        page.evaluate("window.scrollBy(0,130)")
                        page.wait_for_timeout(200)
                    page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
                    page.wait_for_timeout(550)

                def read(page):
                    return page.locator("#toc a.read").evaluate_all("links=>links.map(a=>a.hash)")

                scroll(first)
                a = read(first)
                scroll(second)
                b = read(second)
                first.goto(base + "/index.html")
                first.wait_for_timeout(350)
                saved = read(first)
                outcomes.append(
                    dict(
                        wait_for_layout=careful,
                        first=a,
                        second=b,
                        saved=saved,
                        lost=sorted((set(a) | set(b)) - set(saved)),
                        both={"#sec-2-1", "#sec-4-1"} <= set(saved),
                    )
                )
                ctx.close()
        br.close()
    return outcomes


def volume(root):
    root.mkdir()
    ok(root, "init_project")
    enc = tiktoken.get_encoding("o200k_base")
    doc = Document()
    doc.add_paragraph("ระยะทางในบทเรียน")
    seed = root / "seed.docx"
    doc.save(seed)
    with zipfile.ZipFile(seed) as z:
        files = [(name, z.read(name)) for name in z.namelist()]
    for n in range(100):
        with zipfile.ZipFile(root / f"sources/{n + 1} บทเรียน.docx", "w", zipfile.ZIP_DEFLATED) as z:
            for key, raw in files:
                if key == "word/document.xml":
                    raw = raw.replace(b"</w:t>", f" {n + 1}</w:t>".encode(), 1)
                z.writestr(key, raw)

    def measure(script, *args):
        proc = fx.run(script + ".py", *args, root=str(root))
        assert proc.returncode == 0
        return len(
            enc.encode(proc.stdout.replace(str(root).replace("\\", "\\\\"), "<book>").strip())
        ), json.loads(proc.stdout)

    initial, _ = measure("scan_sources", "--status", "--limit", "0")
    conversion, body = measure("extract_office", "--all")
    first, queue = measure("scan_sources", "--status", "--limit", "25")
    cache, again = measure("extract_office", "--all")
    return dict(
        file_count=len(body["extracted"]),
        failures=body["failed"],
        status_tokens=initial,
        conversion_tokens=conversion,
        first_25_tokens=first,
        first_read=len(queue["extract"]),
        cached_count=again["cached"],
        repeat_tokens=cache,
    )


def upgrade(root):
    root.mkdir()
    ok(root, "init_project")
    doc = Document()
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Exams"
    table.cell(0, 2).text = "Bonus"
    for i, v in enumerate(["40", "55", "4"]):
        table.cell(1, i).text = v
    source = "sources/1 grades.docx"
    doc.save(root / source)
    with zipfile.ZipFile("book-kit-codex-1.6.0.zip") as archive:
        archive.extractall(root / "legacy")

    def old(name, *args):
        p = subprocess.run(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(root / "legacy/plugins/book-kit/scripts" / (name + ".py")),
                "--root",
                str(root),
                *args,
            ],
            capture_output=True,
            encoding="utf8",
        )
        assert p.returncode == 0, (p.stdout, p.stderr)
        return json.loads(p.stdout)

    old("extract_office", "--all")
    entry = old("scan_sources", "--status")["extract"][0]
    write(
        root / entry["extraction"],
        f"""---
source: {source}
read_id: {entry["read_id"]}
chapter: "1"
---

# Units
## U1 [l.1-{entry["lines"]}] (important) คะแนน
- teaches: คะแนนสอบ 40 และ 55
""",
    )
    old("sync_state", "--stamp")
    old("scan_sources", "--commit")
    s = state(root)
    current = ok(root, "extract_office", "--all")["extracted"][0]
    next_item = state(root)["extract"][0]
    return dict(
        refresh=s["office"]["refresh"],
        prior=current["upgraded_from"],
        reason=next_item["reason"],
        has_merge="[merged left]" in (root / current["cache"]).read_text("utf8"),
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="independent170-") as temp:
        base = Path(temp)
        kit = base / "release"
        filename = Path("book-kit-codex-1.7.0.zip")
        with zipfile.ZipFile(filename) as z:
            assert all(Path(k).read_bytes() == z.read(k) for k in z.namelist())
            z.extractall(kit)
        sys.path.insert(0, str(kit / "tests"))
        import make_fixture as fx

        data = dict(zip_sha256=hashlib.sha256(filename.read_bytes()).hexdigest())
        for case in (context, moves, office, readers, tabs, volume, upgrade):
            data[case.__name__] = case(base / case.__name__)
        print(json.dumps(data, indent=2, ensure_ascii=False))
