"""Regression tests for the eight findings from the 1.4.0 review. Standard library only."""
import json
import re
import zipfile
from pathlib import Path


def charts(t):
    root = t.project("v150-charts")
    source = "sources/ch2/2.9 charts.pptx"
    deck = Path(root, source)
    ns = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    def series(n, values):
        length = len(values)
        cats = "".join(f'<c:pt idx="{i}"><c:v>D{i+1}</c:v></c:pt>' for i in range(length))
        vals = "".join(f'<c:pt idx="{i}"><c:v>{val}</c:v></c:pt>' for i, val in enumerate(values)
                       if val is not None)
        return (f'<c:ser><c:tx><c:v>Group{n}</c:v></c:tx><c:cat><c:strLit>{cats}</c:strLit></c:cat>'
                f'<c:val><c:numLit><c:ptCount val="{length}"/>{vals}</c:numLit></c:val></c:ser>')

    def convert(last, missing=False):
        data = [series(1, list(range(1, 41)) + [last]),
                "".join(series(i, [1, i if i < 13 else last]) for i in range(1, 14)),
                series(1, [None, 0, None, 300, None])]
        t.tiny_pptx(deck, ["A", "B", "C"])
        with zipfile.ZipFile(deck) as z:
            entries = {k: z.read(k) for k in z.namelist()}
        for i, body in enumerate(data, 1):
            path = f"ppt/slides/slide{i}.xml"
            frame = (f'<p:graphicFrame><a:graphic><a:graphicData uri="{ns}">'
                     f'<c:chart xmlns:c="{ns}" xmlns:r="{rel}" r:id="r1"/>'
                     '</a:graphicData></a:graphic></p:graphicFrame>')
            entries[path] = entries[path].replace(b"</p:spTree>", (frame + "</p:spTree>").encode())
            entries[f"ppt/slides/_rels/slide{i}.xml.rels"] = (
                f'<Relationships><Relationship Id="r1" Type="{rel}/chart" Target="../charts/chart{i}.xml"/></Relationships>')
            if not missing or i != 1:
                entries[f"ppt/charts/chart{i}.xml"] = f'<c:chartSpace xmlns:c="{ns}">{body}</c:chartSpace>'
        with zipfile.ZipFile(deck, "w") as z:
            for k, v in entries.items():
                z.writestr(k, v)
        return t.J(t.run("extract_office.py", "--all", root=root))

    def item():
        return next(x for x in t.scan(root)["extract"] if x["path"] == source)

    assert not convert(8765)["failed"]
    notes = item()["extraction"]
    t.slide_extraction(root, notes.split("extractions/")[1], source, [1, 2, 3])
    assert t.sync(root, "--stamp")[0] == 0
    t.edit(Path(root, notes), "extractor: 7", "extractor: 4")
    t.check("F1: v4 chart notes need fresh review", item()["reason"] == "office_recovered"
            and "office.recovered" in t.codes(t.sync(root, "--stamp")[1]))
    t.edit(Path(root, notes), "extractor: 4", "extractor: 7")
    assert not convert(9876)["failed"]
    change = item()
    text = t.read(Path(root, change["read"]))
    t.check("F1: chart tails and series 13 survive", "D41=9876" in text and "Group13: D1=1, D2=9876" in text)
    t.check("F1: revisit changed chart slides only", change.get("keep") == [{"unit": 3, "at": "s.3"}]
            and change.get("read_ranges") == ["s.1-2"], change)
    t.check("F2: leading, middle and trailing gaps differ from zero",
            "D1=[blank], D2=0, D3=[blank], D4=300, D5=[blank]" in text)
    t.check("F1: missing chart blocks conversion and reuse", bool(convert(9876, True)["failed"])
            and "read" not in item() and "keep" not in item())


def audits(t):
    finding = dict(severity="major", type="accuracy", location="ch-1.html#sec-1",
                   description="Missing qualifier", suggested_fix="Restore the condition")
    root = t.project("v150-audit")
    assert t.build(root)[0] == 0
    folder = Path(root, ".book-state/audits")

    def part(n, name, findings):
        t.write(folder / f"audit-{n}.part-{name}.json", json.dumps(dict(findings=findings)))

    def merge(*args):
        return t.sync(root, "--merge-audit", *args)

    part(1, "ch-1", [finding])
    rc, result = merge("--mode", "full")
    a = t.scan(root)["audit"]
    t.check("F6: no code for incomplete coverage or mixed content and script findings",
            rc == 0 and a["approval"].get("blocked") and "code" not in a["approval"]
            and "confirmation" not in result["audit"] and "cross" in a["needs_review"])
    import kitlib
    code = kitlib.approval_code(json.loads(t.read(folder / "audit-1.json")))
    t.user_event(root, "approve " + code)
    t.check("F6: incomplete reports cannot authorize edits through hook or script",
            not (folder / "confirmation.json").exists()
            and "audit.evidence" in t.codes(t.sync(root, "--set-audit", "approved", "--confirm", code)[1]))
    for label, bad in (("empty object", {}), ("blank description", dict(finding, description=" ")),
                       ("missing fix", dict(finding, suggested_fix=None)), ("invalid location", dict(finding, location=[]))):
        part(2, "ch-1", [bad])
        rc, result = merge("--mode", "scope", "--expect", "1")
        t.check("F7: reject " + label, rc and "audit.finding" in t.codes(result)
                and not (folder / "audit-2.json").exists() and (folder / "audit-2.part-ch-1.json").exists())
    for label in ["ch-1", "ch-2", "ch-3", "ch-4", "cross"]:
        part(2, label, [])
    rc, result = merge("--mode", "full")
    t.check("F6: complete evidence restores approval for the carried real issue",
            rc == 0 and "confirmation" in result["audit"] and len(result["audit"]["findings"]) == 1, result)
    assert t.approve(root)[0] == 0
    t.edit(t.draft(root, "1"), "ปูคำศัพท์", "อธิบายคำศัพท์")
    t.edit(t.draft(root, "4"), "เพียงสองตัว", "เพียงสามตัว")
    assert t.build(root)[0] == 0
    path = folder / "audit-2.part-recheck.json"
    data = dict(results=[dict(id="F1", resolution="fixed")], findings=[{}])
    t.write(path, json.dumps(data))
    t.check("F7: invalid fix-introduced finding cannot consume verdict", "audit.finding" in t.codes(merge()[1]))
    t.write(path, json.dumps(dict(data, findings=[])))
    rc, result = merge()
    state = t.scan(root)["audit"]
    t.check("F3: close the authorized finding but invalidate changed chapter and overview",
            rc == 0 and result["audit"]["recheck"]["fixed"] == ["F1"] and state.get("stale")
            and not state["scope_verified"] and state["needs_review"] == ["ch-4", "cross"]
            and "ch-4" not in state["parts"] and "cross" not in state["parts"], state)
    part(3, "ch-4", [])
    assert merge("--mode", "scope", "--expect", "4")[0] == 0
    t.check("F3: chapter-only review cannot clear pending cross review", t.scan(root)["audit"].get("needs_review") == ["cross"])
    part(4, "cross", [])
    assert merge("--mode", "scope", "--expect", "cross")[0] == 0
    state = t.scan(root)["audit"]
    t.check("F3: new evidence clears pending reviews without claiming a full review",
            not state.get("needs_review") and not state["stale"] and state["parts"] == ["cross"])


def publication(t):
    root = t.project("v150-config", 1)
    assert t.build(root)[0] == 0
    for key, changes in [("palette", dict(palette="ocean")),
                         ("questions", dict(raw={"content": {"recall_questions": False}})),
                         ("author", dict(author="New author"))]:
        t.set_config(root, **changes)
        t.check("F4: changed " + key + " blocks review until rebuilt",
                "book.config_changed" in t.codes(t.validate(root)[1]) and not t.scan(root)["audit"]["review_id"])
        assert t.build(root)[0] == 0
    t.set_config(root, raw={"audit": {"max_source_spot_checks": 3}})
    t.check("F4: regenerated palette and recall settings apply, budget needs no rebuild",
            'data-palette="ocean"' in t.read(Path(root, "book/index.html"))
            and ".callout.recall{display:none}" in t.read(Path(root, "book/assets/theme.css"))
            and t.validate(root)[0] == 0 and t.scan(root)["audit"]["review_id"])
    record = Path(root, ".book-state/published.json")
    data = json.loads(t.read(record))
    del data["render_config"]
    t.write(record, json.dumps(data))
    t.check("F4: a legacy record requires one rebuild", "book.unverified" in t.codes(t.validate(root)[1])
            and t.build(root)[0] == 0 and t.validate(root)[0] == 0)

    root = t.project("v150-order")
    plan = t.load_plan(root)
    sections = plan["chapters"][1]["sections"]
    sections.insert(3, sections.pop())
    t.save_plan(root, plan)
    draft = t.draft(root, "2")
    raw = t.read(draft)
    a, b, c = (raw.index(x) for x in ('<h3 id="sec-2-2-2">', '<h2 id="sec-2-3">', '<div class="callout summary">'))
    t.write(draft, raw[:a] + raw[b:c] + raw[a:b] + raw[c:])
    t.check("F5: interleaved branches rejected even when draft follows plan",
            "plan.subtree" in t.codes(t.sync(root, "--plan")[1]) and t.build(root)[0] != 0
            and not Path(root, "book/ch-2.html").exists())

    root = t.project("v150-svg")
    assert t.build(root)[0] == 0
    page = Path(root, "book/index.html")
    original = t.read(page)
    swapped = original.replace("ch-2.html#sec-2-1", "MOVE", 1).replace(
        "ch-2.html#sec-2-2", "ch-2.html#sec-2-1", 1).replace("MOVE", "ch-2.html#sec-2-2", 1)
    t.write(page, swapped)
    t.check("F5: detect out-of-order TOC links even if all targets exist",
            "toc.order" in t.codes(t.validate(root)[1]))
    t.write(page, original)
    assert t.build(root)[0] == 0
    draft = t.draft(root, "3")
    raw = t.read(draft)
    circle = '<defs><circle id="dot" r="8"/></defs>'
    for label, inner, draws in [
        ("unused definition", circle, False),
        ("missing reference", circle + '<use href="#missing"/>', False),
        ("cyclic references", '<defs><g id="a"><use href="#a"/></g></defs><use href="#a"/>', False),
        ("unused symbol", '<symbol id="icon"><text>Title</text></symbol>', False),
        ("local reference", circle + '<use href="#dot"/>', True),
        ("forward reference", '<use xlink:href="#dot"/>' + circle, True),
        ("symbol instance", '<symbol id="icon"><circle r="5"/></symbol><use href="#icon"/>', True),
        ("vertical line", '<line x1="3" y1="1" x2="3" y2="20" stroke="currentColor"/>', True),
    ]:
        t.write(draft, re.sub(r'(<svg\b[^>]*>).*?</svg>', r'\1' + inner + '</svg>', raw, flags=re.DOTALL))
        rc, result = t.build(root)
        t.check("F8: " + label, rc == 0 if draws else rc != 0 and "supplement.figure_empty" in t.codes(result, "errors"), result)
