"""Independent CLI regressions for the 1.5.0 audit. No Office installation required."""

import json
import re
from pathlib import Path


def office(t):
    import extract_office as office_reader
    import kitlib
    from xml.etree import ElementTree as ET

    class Chart:
        def __init__(self, body):
            self.data = (
                f'<c:bubbleChart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                f"<c:ser>{body}</c:ser></c:bubbleChart>"
            ).encode()
            self.zip = self

        def xml(self, part):
            return ET.fromstring(self.data)

        def read(self, part):
            return self.data

    def axis(name, values):
        pts = "".join(
            f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values) if v is not None
        )
        return f'<c:{name}><c:numLit><c:ptCount val="3"/>{pts}</c:numLit></c:{name}>'

    xy = axis("xVal", [2, 5, 7]) + axis("yVal", [65, 0, 90])
    stats = dict.fromkeys(office_reader.STAT_KEYS, 0)
    chart = Chart(xy + axis("bubbleSize", [8421, None, 0]))
    out = "\n".join(office_reader.chart_lines(chart, "chart", stats))
    t.check(
        "F1: preserve bubble indices, blanks and zero",
        "#1 (x=2, y=65, bubbleSize=8421)" in out
        and "#2 (x=5, y=0, bubbleSize=[blank])" in out
        and "#3 (x=7, y=90, bubbleSize=0)" in out,
        out,
    )
    t.check("F1: v5 cache requires another look at bubble charts", kitlib.office_recovered(stats, 5) > 0)
    for data in (xy, xy + axis("bubbleSize", [None, None, None])):
        try:
            office_reader.chart_lines(Chart(data), "chart", stats)
        except ValueError as exc:
            assert "bubble" in str(exc)
        else:
            raise AssertionError("incomplete bubble series accepted")
    t.check("F1: missing bubble series or wholly empty size dimension blocks conversion", True)
    root = t.project("v160-word")
    styles = (
        '<w:styles xmlns:w="{W}">'
        '<w:style w:styleId="Sq"><w:basedOn w:val="Power"/></w:style>'
        '<w:style w:styleId="Power"><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'
        '<w:style w:styleId="Sub"><w:rPr><w:vertAlign w:val="subscript"/></w:rPr></w:style></w:styles>'
    )
    body = (
        '<w:p><w:r><w:t>10</w:t></w:r><w:r><w:rPr><w:rStyle w:val="Sq"/></w:rPr><w:t>2</w:t></w:r>'
        "<w:r><w:t> = 100</w:t></w:r></w:p>"
        '<w:p><w:r><w:t>x</w:t></w:r><w:r><w:rPr><w:rStyle w:val="Sub"/></w:rPr><w:t>1</w:t></w:r>'
        '<w:r><w:rPr><w:rStyle w:val="Power"/><w:vertAlign w:val="baseline"/></w:rPr><w:t>2</w:t></w:r></w:p>'
    )
    t.tiny_docx(Path(root, "sources/ch2/2.9 powers.docx"), body, {"word/styles.xml": styles})
    result = t.J(t.run("extract_office.py", "--all", root=root))["extracted"][0]
    md = t.read(Path(root, result["cache"]))
    t.check(
        "F5: inherited character scripts and explicit baseline override",
        "10² = 100" in md and "x₁2" in md,
        md,
    )
    t.check(
        "F5: v5 Word notes need re-reading only when styles affected the output",
        kitlib.office_recovered(result["stats"], 5) == 2 and not kitlib.office_recovered({"scripts": 2}, 5),
    )


def reports(t):
    import kitlib

    issue = dict(
        severity="minor",
        type="clarity",
        location="ch-2.html#sec-2-1",
        description="Clarify the heading",
        suggested_fix="Use the word summary",
    )

    def merge(n, labels, verdict=None):
        for label in labels:
            part = {"findings": [issue] if n == 1 and label == "ch-2" else []}
            if verdict and label == "ch-2":
                part["prior"] = [dict(id="F1", resolution=verdict)]
            t.write(folder / f"audit-{n}.part-{label}.json", json.dumps(part))
        rc, res = t.sync(root, "--merge-audit", "--mode", "scope", "--expect", *labels)
        assert rc == 0, res
        return res["audit"]

    for case in ["approved", "collateral", "recap", "carry"]:
        root = t.project("v160-" + case)
        folder = Path(root, ".book-state/audits")
        assert not t.build(root)[0]
        merge(1, ["ch-2", "cross"])
        if case == "carry":
            t.check(
                "F3: unchanged carried evidence can still be approved",
                "confirmation" in merge(2, ["ch-1", "cross"]),
            )
        else:
            assert not t.approve(root)[0]
        path = t.draft(root, "2")
        t.edit(path, "2.1 ค่ากลางของข้อมูล", "2.1 สรุปค่ากลางของข้อมูล")
        if case == "collateral":
            t.edit(path, "160 / 4 = 40", "160 / 4 = 400")
        if case == "recap":
            t.edit(path, "ค่ากลางบอกตำแหน่งของข้อมูล", "ค่ากลางใช้สรุปข้อมูล")
        assert not t.build(root)[0]
        if case == "carry":
            a = merge(3, ["ch-1", "cross"])
            state = t.scan(root)["audit"]
            t.check(
                "F3: stale carried evidence blocks both merge and status codes",
                a["needs_review"] == ["ch-2"]
                and "confirmation" not in a
                and state["approval"].get("blocked")
                and "code" not in state["approval"],
                state,
            )
            code = kitlib.approval_code(json.loads(t.read(folder / "audit-3.json")))
            t.check(
                "F3: stale approval rejected by hook and command",
                t.approve(root, code)[0] != 0 and not (folder / "confirmation.json").exists(),
            )
            t.check(
                "F3: repeated partial review cannot refresh stale finding",
                "confirmation" not in merge(4, ["ch-1"]) and "confirmation" not in merge(5, ["ch-2"]),
            )
            t.check(
                "F3: chapter verdict closes the carried issue",
                merge(6, ["ch-2"], "fixed")["status"] == "clean"
                and not t.scan(root)["audit"].get("needs_review"),
            )
            continue
        t.write(
            folder / "audit-1.part-recheck.json",
            json.dumps(dict(results=[dict(id="F1", resolution="fixed")])),
        )
        rc, result = t.sync(root, "--merge-audit")
        assert not rc, result
        state = t.scan(root)["audit"]
        if case == "approved":
            t.check(
                "F2: only the requested section changed",
                not state["stale"] and state["scope_verified"],
                state,
            )
        else:
            t.check(
                "F2: require renewed review for " + case,
                state["stale"]
                and not state["scope_verified"]
                and state["needs_review"] == ["ch-2", "cross"],
                state,
            )


def publication(t):
    root = t.project("v160-config", 1)
    t.copy_drafts(root, 2)
    assert not t.build(root)[0]
    index = Path(root, "book/index.html")
    old = index.read_bytes()
    cfg = Path(root, "book.config.json")
    t.write(cfg, '{"content":{"level":1},')
    s = t.scan(root)
    t.check(
        "F4: config error suppresses audit and write work",
        not s["audit"]["review_id"] and s["level"]["book"] == 1 and s["level"]["config"] is None,
    )
    for name, func, field in (
        ("plan", lambda r: t.sync(r, "--plan"), "problems"),
        ("build", t.build, "errors"),
        ("validate", t.validate, "problems"),
    ):
        rc, result = func(root)
        t.check(
            "F4: invalid config stops " + name, rc and "config.unreadable" in t.codes(result, field), result
        )
    t.check(
        "F4: cannot commit bad config or replace the old edition",
        t.run("scan_sources.py", "--commit", root=root).returncode and index.read_bytes() == old,
    )
    cfg.unlink()
    t.check(
        "F4: missing config has its own diagnostic", "config.missing" in t.codes(t.build(root)[1], "errors")
    )
    root = t.project("v160-supplements")
    assert not t.build(root)[0]
    path = t.draft(root, "2")
    source = t.read(path)
    old = Path(root, "book/ch-2.html").read_bytes()
    for name, inner in (
        ("empty", ""),
        ("hidden", "<span hidden>hidden</span>"),
        ("blank", "<em>&nbsp;&#8203;</em>"),
        ("nested", "<p>เหตุผลที่ต้องปรับตัวหารคือ <strong>เราใช้ค่าเฉลี่ยจากกลุ่มตัวอย่าง</strong></p>"),
    ):
        html, n = re.subn(
            r'(<div data-supplement="S-2\.2\.2\.1-a">).*?</div>',
            r"<p>สำหรับกลุ่มตัวอย่าง ให้ใช้ตัวหาร n − 1 ในการคำนวณความแปรปรวน</p>\1" + inner + "</div>",
            source,
            flags=re.S,
        )
        assert n == 1
        t.write(path, html)
        rc, b = t.build(root)
        t.check(
            "F6: " + name + " text supplement",
            rc == 0
            if name == "nested"
            else rc
            and "supplement.text_empty" in t.codes(b, "errors")
            and old == Path(root, "book/ch-2.html").read_bytes(),
            b,
        )


def paging(t):
    root = t.project("v160-paging")

    def scan(limit, cursor=None):
        return t.run(
            "scan_sources.py",
            "--status",
            "--limit",
            str(limit),
            *(["--cursor", cursor] if cursor else []),
            root=root,
        )

    for i in range(13):
        t.write(Path(root, f"sources/ch2/2.9-{i} บทเรียน.md"), f"lesson {i}")
    full = t.scan(root)["extract"]
    summary = t.J(scan(0))
    t.check(
        "paging: summary counts all work but cannot start a review",
        len(full) == 13
        and summary["page"]["total_pending"] == 13
        and not summary["extract"]
        and not summary["audit"]["review_id"],
    )

    def get_page(cursor=None):
        return t.J(scan(5, cursor))

    first = get_page()
    cursor = first["page"]["next_cursor"]
    entry = first["extract"][0]
    t.write(
        Path(root, entry["extraction"]),
        f'---\nsource: {entry["path"]}\nchapter: "2"\n---\n\n## U1 [l.1] (important) topic\n- teaches: lesson\n',
    )
    second = get_page(cursor)
    third = get_page(second["page"]["next_cursor"])
    t.check(
        "paging: shrinking queue does not skip paths or change read IDs",
        second["page"]["total_pending"] == 12
        and first["extract"] + second["extract"] + third["extract"] == full
        and not third["page"]["more"]
        and not third["page"]["next_cursor"],
        second["page"],
    )
    t.write(Path(root, entry["path"]), "source revision")
    bad = scan(5, cursor)
    t.check(
        "paging: invalidate cursor on edited inputs", bad.returncode and "scan.cursor" in t.codes(t.J(bad))
    )
