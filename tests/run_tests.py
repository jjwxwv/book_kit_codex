#!/usr/bin/env python3
"""Regression suite for Book Kit for Codex (no test framework needed).

  python3 tests/run_tests.py            # script battery (standard library only)
  python3 tests/run_tests.py --browser  # + real-browser tests of the built book (needs Playwright + Chromium)

Every case builds a throw-away project from tests/fixtures (the same plan serves both summary
levels) and drives the real scripts. Exit code 0 = all passed.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from make_fixture import (FIX, REPO, SCRIPTS, SOURCES, copy_drafts, extraction_text, make_project,  # noqa: E402
                          run, set_config, source_text)

PLUGIN = os.path.join(REPO, "plugins", "book-kit")
SKILL = os.path.dirname(SCRIPTS)
TEMPLATES = os.path.join(SKILL, "templates")
RESULTS = []
TMP = tempfile.mkdtemp(prefix="bookkit-tests-")


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"   <- {str(detail)[:400]}"))


def J(proc):
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return {"_stdout": proc.stdout, "_stderr": proc.stderr}


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write(path, text):
    # Simulate a fresh analyst response bound to the version read by this fixture.
    from pathlib import Path
    import hashlib
    if ".part-" in Path(path).name and text.startswith("{") and '"mode"' in text:
        # A simulated auditor gets the scan snapshot before producing its part.
        data = json.loads(text)
        # Older workflow tests simulate a complete inspection of the sample program in 3.3.
        # Explicit mechanisms (including an empty map) always take precedence.
        if data.get("mode") == "chapter" and data.get("level") == 2 and "mechanisms" not in data:
            cid = str(data.get("chapter"))
            sample = Path(path).parents[1] / "drafts/L2" / f"ch-{cid}.html"
            if cid.isdigit() and sample.is_file() and "posterior = sens * prior" in read(sample):
                data["mechanisms"] = {f"{cid}.3": {
                    "flow": "แล้วบวกสองส่วนเพื่อหาสัดส่วนผลบวกทั้งหมด",
                    "change": "เมื่อไม่มีผลบวกจากกลุ่มที่ไม่ป่วย ตัวตั้งกับตัวหารจะเท่ากัน"}}
        if "snapshot" not in data:
            data["snapshot"] = scan(str(Path(path).parents[2]))["audit_snapshot"]
        text = json.dumps(data, ensure_ascii=False)
    if "extractions" in Path(path).parts and text.startswith("---\nsource: ") and "\nsha256:" not in text and "\nread_id:" not in text:
        root = next(p for p in Path(path).parents if p.name == ".book-state").parent
        source = root / text.splitlines()[1].split(": ", 1)[1]
        if source.is_file():
            snapshot = hashlib.sha256(source.read_bytes()).hexdigest()
            text = text.replace("---\nsource: ", f"---\nread_id: {snapshot}\nsource: ", 1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def edit(path, old, new, count=1):
    text = read(path)
    assert old in text, f"{old[:40]!r} not in {path}"
    write(path, text.replace(old, new, count))


def project(name, level=2):
    return make_project(os.path.join(TMP, name), level)


def build(root, *args):
    p = run("build_book.py", *args, root=root)
    return p.returncode, J(p)


def rejected_candidate(root):
    rc, result = build(root)
    assert rc == 1 and result.get("written") == [], result
    return rc, {"problems": result["errors"], "warnings": result.get("validationWarnings", [])}


def validate(root):
    p = run("validate_book.py", root=root)
    return p.returncode, J(p)


def scan(root):
    return J(run("scan_sources.py", "--status", root=root))


def sync(root, *args):
    p = run("sync_state.py", *args, root=root)
    return p.returncode, J(p)


def codes(report, key="problems"):
    return [x["code"] for x in report.get(key, [])]


def draft(root, cid, level=2):
    return os.path.join(root, ".book-state", "drafts", f"L{level}", f"ch-{cid}.html")


def page(root, name):
    return os.path.join(root, "book", name)


def plan_path(root):
    return os.path.join(root, ".book-state", "plan", "book-plan.json")


def coverage_path(root):
    return os.path.join(root, ".book-state", "plan", "coverage.json")


def extraction(root, rel):
    return os.path.join(root, ".book-state", "extractions", *rel.split("/"))


def load_plan(root):
    return json.loads(read(plan_path(root)))


def save_plan(root, plan):
    write(plan_path(root), json.dumps(plan, ensure_ascii=False, indent=1))


def section(plan, sid):
    return next(s for ch in plan["chapters"] for s in ch["sections"] if s["id"] == sid)


def book_data(root):
    text = read(page(root, "assets/book-data.js"))
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def touch_draft(root, cid, level=2):
    """What a writer does at the end of every run: bump the stamp's rev."""
    text = read(draft(root, cid, level))
    m = re.search(r'(<!-- book-kit:draft chapter="[^"]*" level="\d+")(?: rev="(\d+)")?( -->)', text)
    write(draft(root, cid, level), text.replace(m.group(0), f'{m.group(1)} rev="{int(m.group(2) or 0) + 1}"{m.group(3)}', 1))
    # This fixture simulates a writer explicitly reviewing unchanged assigned sections.
    ledger = os.path.join(os.path.dirname(draft(root, cid, level)), "inputs.json")
    if os.path.isfile(ledger):
        required = json.loads(read(ledger)).get("briefed", {}).get(str(cid), {}).get("required", {})
        if required:
            rev = int(m.group(2) or 0) + 1
            path = draft(root, cid, level)
            write(path, read(path).replace("\n", f'\n<!-- book-kit:reviewed rev="{rev}" sections="{",".join(required)}" -->\n', 1))



# ----------------------------------------------------------------------------- cases
def t_guards():
    empty = os.path.join(TMP, "not-a-project")
    os.makedirs(empty)
    for script, args in (("scan_sources.py", ("--status",)), ("validate_book.py", ()), ("build_book.py", ()),
                         ("sync_state.py", ("--stamp",)), ("extract_office.py", ("x.pptx",))):
        check(f"guard: {script} refuses a non-project (exit 2)", run(script, *args, root=empty).returncode == 2)
    p = run("make_palette.py", "--check", root=empty)
    check("make_palette --check works outside a project and passes", p.returncode == 0 and J(p).get("status") == "PASS", p.stdout[:200])


def t_init():
    root = os.path.join(TMP, "init")
    os.makedirs(root)
    a = J(run("init_project.py", "--title", "ทดสอบ", root=root))
    cfg = json.loads(read(os.path.join(root, "book.config.json")))
    check("init: scaffolds config with level 2, palette and parallelism",
          cfg["content"]["level"] == 2 and cfg["ui"]["palette"] == "notebook"
          and cfg["pipeline"]["max_parallel_agents"] == 6 and cfg["book"]["title"] == "ทดสอบ", cfg)
    check("init: no dead config keys are scaffolded",
          not {"english_terms_on_first_use", "supplement_policy", "figures"} & set(cfg["content"]), cfg["content"])
    check("init: Codex guidance and custom agents installed", os.path.isfile(os.path.join(root, "AGENTS.md"))
          and len(os.listdir(os.path.join(root, ".codex", "agents"))) == 5)
    check("init: no configuration or permission changes", not os.path.exists(os.path.join(root, ".codex", "config.toml")))


    b = J(run("init_project.py", root=root))
    check("init: idempotent (second run creates nothing)", a.get("created") and not b.get("created"), b)
    old = os.path.join(TMP, "init-old")
    for rel in ("AGENTS.md", ".codex/agents/book-builder.toml", ".codex/config.toml"):
        write(os.path.join(old, rel), "mine")
    c = J(run("init_project.py", "--level", "1", root=old))
    check("init: user guidance, settings and agents survive", all(read(os.path.join(old, rel)) == "mine"
          for rel in ("AGENTS.md", ".codex/agents/book-builder.toml", ".codex/config.toml"))
          and c["custom_agents_kept"] == [".codex/agents/book-builder.toml"])
    run("init_project.py", "--title", "ignore", "--level", "2", root=old)
    check("init: preserve the level on repeated initialization", scan(old)["config"]["level"] == 1)


    write(os.path.join(root, "templates", "chapter-shell.html"), "<html><body>{{CONTENT_HTML}}</body></html>")
    c = J(run("init_project.py", root=root))
    check("init: reports a pre-v11 templates/ override", "legacyTemplates" in c, c)


def t_build_level2():
    root = project("l2")
    s = scan(root)
    check("scan: diff + config + level blocks", s["summary"]["added"] == 6 and s["config"]["level"] == 2
          and s["config"]["level_name"] == "study" and s["level"]["write_full"] == []
          and s["level"]["write_delta"] == {} and s["kit"] == "2.1.2", s)
    check("scan: nothing has to be read when every source has a current extraction (resume without re-reading)",
          s["extract"] == [] and "state" not in s and "stamp" not in s, s.get("extract"))
    rc, b = build(root)
    check("build: level 2 builds", rc == 0 and b.get("status") == "OK" and b["chapters"] == 4 and b["sections"] == 12, b)
    rc, v = validate(root)
    check("validate: level-2 sample is PASS with 0 problems and 0 warnings",
          rc == 0 and v["status"] == "PASS" and not v["warnings"], (codes(v), v.get("warnings")))
    cov = json.loads(read(coverage_path(root)))
    check("coverage.json is generated from the plan (44 units, one merged)", len(cov) == 44
          and cov["ext:ch2/2.3-review.md#U1"] == {"state": "merged", "into": "2.1"}
          and cov["ext:ch1/1-intro.md#U1"] == {"state": "represented", "section": "1"}, len(cov))
    ch2, ch1, idx = read(page(root, "ch-2.html")), read(page(root, "ch-1.html")), read(page(root, "index.html"))
    check("page: level / tab / palette stamps", 'data-level="2"' in ch2 and 'data-tab="2"' in ch2 and 'data-palette="notebook"' in ch2)
    check("page: section numbers get a styling hook", '<span class="sec-num">2.1</span>' in ch2
          and '<span class="sec-num">2.2.2.1</span>' in ch2)
    check("page: 4-level nesting anchors survive", 'id="sec-2-2-2-1"' in ch2 and "<h4" in ch2)
    check("page: dotless chapter is anchored on the h1", '<h1 id="sec-1">' in ch1)
    check("toc: dotless chapter links with its fragment, others carry a twisty",
          'href="ch-1.html#sec-1"' in ch2 and ch2.count('class="twisty"') == 3)
    check("toc: current chapter expanded, others collapsed", 'class="toc-ch active" data-id="2"' in ch2
          and 'class="toc-ch collapsed" data-id="3"' in ch2)
    check("index: agenda lists every section with depth classes", idx.count('class="agenda-ch"') == 4
          and 'class="d4"><a href="ch-2.html#sec-2-2-2-1"' in idx)
    check("index: no draft-sha meta, level label on the cover", "book-kit:draft-sha" not in idx and "เรียนตั้งแต่พื้นฐาน" in idx)
    data = book_data(root)
    check("book-data: sections, palettes, UI strings and an (empty) id history", len(data["sections"]) == 12
          and len(data["palettes"]) == 4 and data["level"] == 2 and "read_label" in data["t"] and data["slug"]
          and data["idHistory"] == [], data.keys())
    theme = read(page(root, "assets/theme.css"))
    check("theme.css: complete blocks per palette and theme + localized labels",
          'html[data-palette="ocean"][data-theme="dark"]{' in theme and '--l-def:"นิยาม"' in theme and ":root{--bg:" in theme)
    check("theme.css: follows the system dark theme when JavaScript is off",
          '@media (prefers-color-scheme: dark){html:not([data-theme])[data-palette="notebook"]{' in theme)
    check("assets: fonts and scripts copied", os.path.isfile(page(root, "assets/fonts/text-thai-400.woff2"))
          and os.path.isfile(page(root, "assets/app.js")) and os.path.isfile(page(root, "assets/style.css")))
    ledger = json.loads(read(os.path.join(root, ".book-state", "drafts", "L2", "inputs.json")))
    check("build: records what each draft was written from", set(ledger["chapters"]) == {"1", "2", "3", "4"}
          and len(ledger["chapters"]["2"]["sections"]) == 6 and ledger["chapters"]["2"]["draft_sha"], ledger.keys())
    rc, b2 = build(root)
    check("build: idempotent — a second run writes nothing", rc == 0 and b2["written"] == [], b2.get("written"))
    slug = data["slug"]
    set_config(root, title="ชื่อใหม่ทั้งหมด")
    build(root)
    check("build: slug (reader progress key) survives a title change", book_data(root)["slug"] == slug
          and "ชื่อใหม่ทั้งหมด" in read(page(root, "index.html")))
    rc, c = build(root, "--check")
    check("build --check validates inputs without writing", rc == 0 and c.get("checked") is True)
    return root


def t_level_store():
    root = project("switch")
    build(root)
    set_config(root, level=1)
    s = scan(root)
    check("level switch: every chapter needs a first draft at the new level; the old level stays cached",
          s["level"]["write_full"] == ["1", "2", "3", "4"] and s["level"]["config"] == 1 and s["level"]["book"] == 2
          and s["level"]["other_levels_cached"] == {"2": ["1", "2", "3", "4"]}, s["level"])
    before = read(page(root, "ch-2.html"))
    rc, b = build(root)
    check("level switch: build refuses while drafts of the level are missing and writes nothing",
          rc == 1 and codes(b, "errors").count("draft.missing") == 4 and read(page(root, "ch-2.html")) == before, b)
    rc, v = validate(root)
    check("level switch: validator fails pages built at the other level", rc == 1 and "book.level" in codes(v)
          and "draft.missing" in codes(v), codes(v))
    os.makedirs(os.path.dirname(draft(root, "1", 1)), exist_ok=True)
    shutil.copyfile(os.path.join(FIX, "drafts", "L1", "ch-1.html"), draft(root, "1", 1))
    check("level switch: resumable — only unwritten chapters remain", scan(root)["level"]["write_full"] == ["2", "3", "4"])
    copy_drafts(root, 1)
    rc, b = build(root)
    rc2, v = validate(root)
    ch2 = read(page(root, "ch-2.html"))
    check("level switch: level-1 drafts build and validate clean (same plan, coverage, supplements)",
          rc == 0 and rc2 == 0 and not v["warnings"] and 'data-level="1"' in ch2 and "callout recall" in ch2
          and "ฉบับทบทวน" in ch2, (codes(v), v.get("warnings")))
    set_config(root, level=2)
    s = scan(root)
    rc, b = build(root)
    rc2, v = validate(root)
    check("level switch back: the cached level needs no writer at all (zero tokens) and validates clean",
          s["level"]["write_full"] == [] and s["level"]["write_delta"] == {} and rc == 0 and rc2 == 0
          and 'data-level="2"' in read(page(root, "ch-2.html")) and not v["warnings"], (s["level"], codes(v)))
    shutil.copyfile(draft(root, "3", 1), draft(root, "3", 2))
    rc, b = build(root)
    check("level store: a draft stamped with another level than its store is refused", rc == 1
          and codes(b, "errors") == ["draft.level"], b.get("errors"))
    l1 = sum(len(read(os.path.join(FIX, "drafts", "L1", f"ch-{c}.html"))) for c in "1234")
    l2 = sum(len(read(os.path.join(FIX, "drafts", "L2", f"ch-{c}.html"))) for c in "1234")
    check("fixtures: level 1 is denser than level 2 with identical anchors", l1 < l2 and all(
        set(re.findall(r'id="(sec-[\d-]+)"', read(os.path.join(FIX, "drafts", "L1", f"ch-{c}.html"))))
        == set(re.findall(r'id="(sec-[\d-]+)"', read(os.path.join(FIX, "drafts", "L2", f"ch-{c}.html")))) for c in "1234"),
        (l1, l2))
    # a v11.0 project: one draft set directly in .book-state/drafts/
    old = project("legacy-layout")
    base = os.path.join(old, ".book-state", "drafts")
    for name in os.listdir(os.path.join(base, "L2")):
        os.replace(os.path.join(base, "L2", name), os.path.join(base, name))
    os.rmdir(os.path.join(base, "L2"))
    s = scan(old)
    rc, b = build(old)
    check("migration: v11.0 drafts move into their level's store once, losslessly", len(s.get("migrated", [])) == 4
          and os.path.isfile(draft(old, "2")) and not os.path.exists(os.path.join(base, "ch-2.html"))
          and rc == 0 and "migrated" not in scan(old), s.get("migrated"))


def t_freshness_and_supplements():
    root = project("fresh")
    build(root)
    edit(draft(root, "3"), '<h2 id="sec-3-2">', '<p>แก้ไขภายหลัง</p>\n<h2 id="sec-3-2">')
    rc, v = validate(root)
    check("freshness: a draft edited after the build fails book.stale_page", rc == 1 and codes(v) == ["book.stale_page"], codes(v))
    build(root)
    check("freshness: rebuilding clears it", validate(root)[0] == 0)
    edit(draft(root, "3"), ' data-supplement="S-3.3-a"', "")
    rc, v = rejected_candidate(root)
    check("supplements: a planned supplement missing from a stamped draft blocks", rc == 1 and "supplement.missing" in codes(v), codes(v))
    edit(draft(root, "3"), '<figure id="fig-3-3-a">', '<figure id="fig-3-3-a" data-supplement="S-9.9-z">')
    rc, v = rejected_candidate(root)
    check("supplements: an unplanned supplement blocks too", rc == 1 and {"supplement.missing", "supplement.unplanned"} <= set(codes(v)), codes(v))
    text = read(draft(root, "3"))
    write(draft(root, "3"), text.split("\n", 1)[1])          # drop the stamp -> pre-v11 draft
    build(root)
    rc, v = validate(root)
    check("supplements: pre-v11 (unstamped) drafts only warn", rc == 0 and {"supplement.missing", "supplement.unplanned"} <= set(codes(v, "warnings")),
          (codes(v), codes(v, "warnings")))
    plan = load_plan(root)
    plan["chapters"][1]["sections"][0]["supplements"] = [{"id": "S-3.3-a", "type": "figure", "reason": "dup"}]
    save_plan(root, plan)
    check("plan: duplicate supplement ids are rejected", "plan.supplement_dup" in codes(validate(root)[1]))
    root = project("supp-place")
    plan = load_plan(root)
    supp = section(plan, "3.3").pop("supplements")
    section(plan, "3.1")["supplements"] = supp
    save_plan(root, plan)
    build(root)
    rc, v = validate(root)
    check("supplements: one that sits in another section than planned is reported for the auditor",
          "supplement.misplaced" in codes(v, "warnings") and "supplement.missing" not in codes(v), (codes(v), codes(v, "warnings")))


def t_level1_form():
    root = project("form", level=1)
    build(root)
    edit(draft(root, "2", 1), '<h2 id="sec-2-3">', "<p>" + "ข้อความยาวที่ไม่ควรอยู่ในฉบับทบทวน " * 14 + '</p>\n<h2 id="sec-2-3">')
    text = read(draft(root, "4", 1))
    write(draft(root, "4", 1), text[:text.index('<div class="callout recall">')])
    text = read(draft(root, "1", 1))
    a = text.index('<div class="callout summary">')
    write(draft(root, "1", 1), text[:a] + text[text.index('<div class="callout recall">'):])
    build(root)
    rc, v = validate(root)
    w = codes(v, "warnings")
    check("level 1: long prose, a missing recall block and a missing summary are reported (non-blocking)",
          rc == 0 and {"level.long_paragraph", "level.recall_missing", "chapter.summary_missing"} <= set(w), (codes(v), w))
    set_config(root, raw={"content": {"recall_questions": False}})
    build(root)
    check("level 1: recall questions are optional via content.recall_questions",
          "level.recall_missing" not in codes(validate(root)[1], "warnings"))
    l2 = project("form2")
    edit(draft(l2, "2"), '<h2 id="sec-2-3">', "<p>" + "ย่อหน้ายาวในฉบับเรียบเรียง " * 20 + '</p>\n<h2 id="sec-2-3">')
    build(l2)
    check("level 2: long paragraphs are not flagged", "level.long_paragraph" not in codes(validate(l2)[1], "warnings"))


def t_config():
    root = project("cfg")
    set_config(root, level=3)
    rc, b = build(root)
    rc2, v = validate(root)
    s = scan(root)
    check("config: an invalid level stops the build and fails validation",
          rc == 1 and "config.level" in codes(b, "errors") and "config.level" in codes(v) and s["config"].get("issues"), (b, codes(v)))
    set_config(root, level=2.0)
    check("config: 2.0 and \"2\" are accepted as level 2", build(root)[0] == 0)
    set_config(root, level="2", raw={"ui": {"accent": "#ff0000", "palette": "nope"}})
    rc, b = build(root)
    rc2, v = validate(root)
    w = codes(v, "warnings")
    check("config: string level accepted; deprecated ui.accent and unknown palette warn and fall back",
          rc == 0 and rc2 == 0 and "config.deprecated" in w and "config.palette" in w
          and 'data-palette="notebook"' in read(page(root, "index.html")), (b.get("errors"), w))
    set_config(root, raw={"ui": {"palette": "custom", "custom_palette": {
        "label": "ของฉัน", "base": "ocean", "paper": "warm", "chroma": 9,
        "hues": {"primary": "#0f766e", "summary": 95, "bogus": 10}}}})
    write(os.path.join(root, "book.config.json"), read(os.path.join(root, "book.config.json")).replace('"accent": "#ff0000",', ""))
    rc, b = build(root)
    p = run("make_palette.py", "--check", root=root)
    data = book_data(root)
    check("palette: custom palette from config is generated, selectable and AA-clean",
          rc == 0 and p.returncode == 0 and J(p)["status"] == "PASS" and "custom" in J(p)["palettes"]
          and data["palette"] == "custom" and {"name": "custom", "label": "ของฉัน"} in data["palettes"]
          and 'html[data-palette="custom"]{' in read(page(root, "assets/theme.css"))
          and 'data-palette="custom"' in read(page(root, "ch-1.html")), (b, p.stdout[:300]))
    check("palette: invalid custom keys are reported, not fatal", "config.palette" in codes(b, "warnings"), b.get("warnings"))
    set_config(root, language="en", raw={"ui": {"palette": "vivid", "features": {"math_katex_cdn": True, "mermaid_cdn": True}}})
    rc, v = rejected_candidate(root)
    w = sync(root, "--plan")[1]["write"]
    check("i18n: chapters written in another language than book.language are stale as a whole (v11.3)",
          rc == 1 and set(codes(v)) == {"draft.stale"} and "another language" in v["problems"][0]["detail"]
          and all(x["mode"] == "full" and "language" in x.get("reason", "") for x in w.values()) and len(w) == 4, (codes(v), w))
    for cid in w:
        touch_draft(root, cid)                 # the writers wrote every chapter again
    build(root)
    idx = read(page(root, "index.html"))
    check("i18n: language en switches UI strings and <html lang>", '<html lang="en"' in idx and "Contents" in idx
          and "Study edition" in idx and '--l-def:"Definition"' in read(page(root, "assets/theme.css")), codes(v))
    check("i18n: once rewritten the chapters are current in the new language", validate(root)[0] == 0
          and sync(root, "--plan")[1]["write"] == {}, codes(validate(root)[1]))
    check("features: KaTeX auto-render and Mermaid are injected on request",
          "auto-render.min.js" in idx and "left:'\\\\(',right:'\\\\)'" in idx and "mermaid.esm.min.mjs" in idx)
    set_config(root, raw={"pipeline": {"max_parallel_agents": 4, "models": {"writer": "opus", "robot": "x", "analyst": 3}}})
    s = scan(root)
    check("config: per-role model overrides are passed on; unknown roles and non-strings are reported",
          s["config"].get("models") == {"writer": "opus"} and len(s["config"]["issues"]) == 2
          and s["config"]["max_parallel_agents"] == 4, s["config"])


def t_structure_changes():
    root = project("struct")
    build(root)
    plan = load_plan(root)
    plan["chapters"] = plan["chapters"][:3]
    save_plan(root, plan)
    os.remove(os.path.join(root, "sources", "ch4", "4 normal.md"))
    sync(root, "--sources")
    rc, b = build(root)
    check("build: the page of a chapter that left the plan is removed", rc == 0 and b["removed"] == ["ch-4.html"]
          and not os.path.exists(page(root, "ch-4.html")) and "ch-4.html" not in read(page(root, "index.html")), b)
    write(page(root, "notes.html"), "<html><body>mine</body></html>")
    build(root)
    check("build: files it did not generate are never deleted", os.path.exists(page(root, "notes.html")))
    root = project("ph")
    edit(draft(root, "1"), '<div class="callout summary">',
         '<p><code>{{BOOK_TITLE}}</code> และ <code>{{SOMETHING_ELSE}}</code></p>\n<div class="callout summary">')
    build(root)
    ch1 = read(page(root, "ch-1.html"))
    rc, v = validate(root)
    check("build: template-like text in learner content is kept literally and never mistaken for a placeholder",
          rc == 0 and "&#123;&#123;BOOK_TITLE}}" in ch1 and "{{SOMETHING_ELSE}}" in ch1, codes(v))
    os.remove(draft(root, "2"))
    rc, b = build(root)
    check("build: a missing draft stops the build; scan lists the chapter for a full write", rc == 1
          and "draft.missing" in codes(b, "errors") and scan(root)["level"]["write_full"] == ["2"], b.get("errors"))


def t_template_override():
    root = project("tpl")
    old = os.path.join(root, "templates")
    write(os.path.join(old, "chapter-shell.html"), '<html lang="{{LANG}}"><body>{{TOC_HTML}}{{CONTENT_HTML}}</body></html>')
    write(os.path.join(old, "book-shell.html"), '<html lang="{{LANG}}"><body>{{TOC_HTML}}{{AGENDA_HTML}}</body></html>')
    rc, b = build(root)
    check("templates: a pre-v11 project override is refused with nothing written",
          rc == 1 and "templates.contract" in codes(b, "errors") and not os.path.exists(page(root, "index.html")), b)
    shutil.rmtree(old)
    shutil.copytree(TEMPLATES, old)
    edit(os.path.join(old, "book-shell.html"), "{{T_START}}", "{{T_START}} ✦")
    rc, b = build(root)
    rc2, v = validate(root)
    check("templates: a current project override takes precedence", rc == 0 and rc2 == 0 and "✦" in read(page(root, "index.html"))
          and v["stats"]["templates"] == old, (b.get("errors"), codes(v)))


def t_coverage():
    root = project("cov")
    plan = load_plan(root)
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1-U5"]
    section(plan, "4.2")["covers"] = ["ext:ch4/4-normal.md#U4-U5"]
    section(plan, "3.3")["covers"] = ["ext:ch3/3-probability.md#U9-10"]          # "U9-10" is accepted like "U9-U10"
    plan["omitted"] = [
        {"ref": "ext:ch1/1-intro.md#U6", "state": "omitted_justified", "reason": "dropped for brevity"},
        {"ref": "ext:ch4/4-normal.md#U7", "state": "omitted_justified", "reason": "ตัดออกเพื่อความกระชับ"},
        {"ref": "ext:ch4/4-normal.md#U6", "state": "omitted_justified", "reason": "not needed at level 1"},
        {"ref": "ext:ch3/3-probability.md#U12", "state": "omitted_justified", "reason": "tokenization is out of the teaching scope"},
        {"ref": "ext:ch3/3-probability.md#U11", "state": "administrative"}]
    save_plan(root, plan)
    build(root)
    rc, v = validate(root)
    w = codes(v, "warnings")
    check("coverage: brevity- and level-justified omissions warn (EN, TH, level); semantic reasons do not",
          rc == 0 and w.count("coverage.brevity_reason") == 3, (codes(v), w))
    check("coverage: omitting a unit the analyst marked important is put before the auditor",
          w.count("coverage.priority_omitted") == 5, w)
    cov = json.loads(read(coverage_path(root)))
    check("coverage.json mirrors the plan's omissions", cov["ext:ch3/3-probability.md#U11"] == {"state": "administrative"}
          and cov["ext:ch1/1-intro.md#U6"]["reason"] == "dropped for brevity", cov.get("ext:ch1/1-intro.md#U6"))
    root = project("cov2")
    plan = load_plan(root)
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U4-U6"]
    plan["omitted"] = [{"ref": "ext:ch1/1-intro.md#U1", "state": "unresolved"},
                       {"ref": "ext:ch1/1-intro.md#U3", "state": "omitted_justified", "reason": ""}]
    save_plan(root, plan)
    build(root)
    c = codes(validate(root)[1])
    check("coverage: unresolved, gap and empty reason block", {"coverage.unresolved", "coverage.gap", "coverage.reason"} <= set(c), c)
    # a v11.0 project: no "omitted" in the plan, omissions live in a hand-written coverage.json
    root = project("cov-legacy")
    plan = load_plan(root)
    del plan["omitted"]
    s21 = section(plan, "2.1")
    s21["covers"] += s21.pop("merged")
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1-U5"]
    save_plan(root, plan)
    write(coverage_path(root), json.dumps({"ext:ch1/1-intro.md#U6": {"state": "omitted_justified", "reason": "outside the teaching scope"},
                                           "ext:ch1/1-intro.md#U1": {"state": "represented", "section": "1"}}))
    build(root)
    rc, v = validate(root)
    rc2, v2 = validate(root)
    check("coverage: a v11.0 plan keeps its omissions from coverage.json (reported once per run, stable across runs)",
          rc == 0 and rc2 == 0 and codes(v, "warnings").count("plan.legacy_coverage") == 1
          and json.loads(read(coverage_path(root)))["ext:ch1/1-intro.md#U6"]["state"] == "omitted_justified", (codes(v), codes(v, "warnings")))
    plan = load_plan(root)
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1-U4"]
    save_plan(root, plan)
    check("coverage: a unit the old ledger calls represented but no section covers is a gap (ledger and plan cannot disagree)",
          "coverage.gap" in codes(validate(root)[1]))
    root = project("cov-links")
    build(root)
    ch3 = read(page(root, "ch-3.html"))
    write(page(root, "ch-3.html"), ch3.replace('<a href="ch-2.html#sec-2-3">', '<a href="ch-2.html#sec-2-9">', 1))
    c = codes(validate(root)[1])
    check("toc/links: a missing TOC entry and a broken anchor block", "toc.missing" in c and "link.anchor" in c, c)
    write(page(root, "ch-3.html"), ch3.replace('<html lang="th"', '<html lang="en"', 1).replace('id="theme-toggle"', 'id="x"', 1))
    c = codes(validate(root)[1])
    check("ui: wrong lang and a missing marker block", "ui.lang" in c and "ui.marker" in c, c)
    build(root)
    plan = load_plan(root)
    plan["chapters"][0]["sections"].append({"id": "1.1", "title_th": "x", "covers": []})
    save_plan(root, plan)
    check("plan: dotless section mixed with dotted siblings is rejected", "plan.dotless_mix" in codes(validate(root)[1]))


def t_integrity():
    """The accounting chain: what the validator accepts is what the sources contain (F11)."""
    def fresh(name, mutate_plan=None):
        root = project(name)
        if mutate_plan:
            plan = load_plan(root)
            mutate_plan(plan)
            save_plan(root, plan)
        return root
    root = fresh("int-more")
    write(extraction(root, "ch3/3-probability.md"), read(extraction(root, "ch3/3-probability.md")).replace(
        "# Key verbatim", "## U13 [§13] (critical) one more formula\n- teaches: x\n\n## U14 [§14] (critical) and another\n- teaches: y\n\n# Key verbatim"))
    rc, v = rejected_candidate(root)
    check("integrity: units are counted from the body — two the frontmatter does not announce are still demanded",
          rc == 1 and codes(v) == ["coverage.gap"] and "U13–U14" in v["problems"][0]["detail"], v["problems"])
    root = fresh("int-less")
    text = read(extraction(root, "ch3/3-probability.md"))
    write(extraction(root, "ch3/3-probability.md"), text[:text.index("## U9 ")] + "# Key verbatim\n\nnone\n")
    build(root)
    c = codes(validate(root)[1])
    check("integrity: a plan that covers units the extraction does not contain is rejected", "plan.covers_ref" in c, c)
    root = fresh("int-ref", lambda p: section(p, "4.1").update(covers=["ext:ch4/does-not-exist.md#U1-U3", "ext:ch4/4-normal.md#U99", "nonsense"]))
    build(root)
    v = validate(root)[1]
    check("integrity: covers pointing at a missing extraction, a missing unit or nothing are rejected",
          codes(v).count("plan.covers_ref") == 3 and "coverage.gap" in codes(v), codes(v))
    root = fresh("int-dup", lambda p: section(p, "4.2").update(covers=["ext:ch4/4-normal.md#U3-U7"]))
    build(root)
    check("integrity: a unit assigned to two sections is rejected (exactly one state)", "coverage.duplicate" in codes(validate(root)[1]))
    root = fresh("int-num")
    edit(extraction(root, "ch1/1-intro.md"), "## U3 ", "## U9 ")
    rc, s = sync(root, "--stamp")
    check("integrity: unit numbers with gaps are rejected before anything is planned", rc == 1
          and "extraction.unit_numbering" in codes(s), codes(s))
    # stamping: agents never copy hashes or count units
    root = fresh("int-stamp")
    src = "sources/ch4/4 normal.md"
    write(extraction(root, "ch4/4-normal.md"), extraction_text(src, "4", 7, "ch4/4-normal.md", stamped=False))
    v = validate(root)[1]
    check("integrity: an extraction without sha256 blocks (extraction.unstamped) and is not listed for re-reading",
          "extraction.unstamped" in codes(v) and scan(root)["extract"] == [] and scan(root)["stamp"]["count"] == 1, codes(v))
    rc, s = sync(root, "--stamp")
    text = read(extraction(root, "ch4/4-normal.md"))
    check("stamp: sha256, unit count and date are written by the script", rc == 0 and s["stamped"] == ["ch4/4-normal.md"]
          and re.search(r"^sha256: [0-9a-f]{64}$", text, re.M) and "units: 7" in text and "extracted: " in text
          and "stamp" not in scan(root), (s, text[:200]))
    write(extraction(root, "ch4/4-normal.md"), extraction_text(src, "4", 7, "ch4/4-normal.md", stamped=False).replace(
        "# Key verbatim", "<!-- continue -->\n\n# Key verbatim"))
    rc, s = sync(root, "--stamp")
    sc = scan(root)
    check("stamp: an unfinished extraction is not stamped, blocks, and stays on the read list",
          rc == 1 and s["unfinished"] == ["ch4/4-normal.md"] and "extraction.incomplete" in codes(s)
          and [x["reason"] for x in sc["extract"]] == ["incomplete"], (s, sc["extract"]))
    # a source that changed after it was extracted
    root = fresh("int-outdated")
    build(root)
    run("scan_sources.py", "--commit", root=root)
    write(os.path.join(root, "sources", "ch4", "4 normal.md"), source_text("sources/ch4/4 normal.md", 7) + "\n## added later\n")
    sc = scan(root)
    rc, v = validate(root)
    check("freshness: a source edited after extraction is on the read list and blocks validation (extraction.outdated)",
          [(x["path"], x["reason"]) for x in sc["extract"]] == [("sources/ch4/4 normal.md", "changed")]
          and rc == 1 and codes(v) == ["extraction.outdated"], (sc["extract"], codes(v)))
    run("scan_sources.py", "--commit", root=root)
    check("freshness: committing the manifest cannot hide it", [x["reason"] for x in scan(root)["extract"]] == ["changed"]
          and "extraction.outdated" in codes(validate(root)[1]))


def tiny_pdf(path, pages):
    """A minimal multi-page PDF written by hand (no library needed)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Count %d /Kids [%s] >>" % (pages, " ".join(f"{3 + i} 0 R" for i in range(pages)))]
    objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>" for _ in range(pages)]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(out)


def t_pdf_and_paths():
    sys.path.insert(0, SCRIPTS)
    import kitlib
    root = project("pdf")
    pdf = "sources/ch4/4.3 long.pdf"
    tiny_pdf(os.path.join(root, *pdf.split("/")), 45)
    item = [x for x in scan(root)["extract"] if x["path"] == pdf][0]
    check("scan: tells the analyst where the extraction of a source belongs", item["extraction"] == ".book-state/extractions/ch4/4.3-long.pdf.md"
          and item["reason"] == "new" and item["chapter"] == "4", item)
    if kitlib.pdf_page_count(os.path.join(root, *pdf.split("/"))) is None:
        print("SKIP  PDF page-count checks (neither pypdf nor pdfinfo is available)")
        return

    check("pdf: reject invalid ranges and paths outside sources",
          run("pdf_pages.py", pdf, "--last", "30", root=root).returncode == 2 and
          run("pdf_pages.py", "../other.pdf", root=root).returncode == 2)
    import importlib.util
    if shutil.which("pdftotext") or importlib.util.find_spec("pypdf"):
        result = run("pdf_pages.py", pdf, "--first", "3", "--last", "4", root=root)
        check("pdf: requested pages only, image-only pages flagged",
              result.returncode == 0 and re.findall(r"--- p\.(\d+) ---", result.stdout) == ["3", "4"]
              and result.stdout.count("Inspect this page") == 2, result.stderr)
    if shutil.which("pdftoppm"):
        result = run("pdf_pages.py", pdf, "--first", "4", "--last", "4", "--render", root=root)
        check("pdf: renders selected page in working state", result.returncode == 0 and J(result)["page"] == 4
              and os.path.isfile(os.path.join(root, J(result)["image"])), result.stderr)

    def units(spans):
        lines = ["---", f"source: {pdf}", 'chapter: "4"', "---", "", "# Units", ""]
        for n, span in enumerate(spans, 1):
            lines += [f"## U{n} [p.{span}] (important) block {n}", "- teaches: x", ""]
        write(extraction(root, "ch4/4.3-long.pdf.md"), "\n".join(lines) + "# Key verbatim\n\nnone\n")
    check("scan: counts the pages of a PDF so the orchestrator can hand out page ranges", item.get("pages") == 45, item)
    units(["1-12", "13-20"])
    rc, y = sync(root, "--stamp")
    check("truncation: a 45-page PDF whose units stop at page 20 blocks", rc == 1 and "extraction.truncated" in codes(y)
          and "pages: 45" in read(extraction(root, "ch4/4.3-long.pdf.md")), codes(y))
    units(["1-12", "13-20", "21-40", "41-45"])
    rc, y = sync(root, "--stamp")
    check("truncation: units that reach the last page pass", "extraction.truncated" not in codes(y)
          and "extraction.locator_gap" not in codes(y, "warnings"), (codes(y), codes(y, "warnings")))
    # a changed source extracted again under another file name: the new text adopts the established path
    src = os.path.join(root, "sources", "ch1", "1 intro.md")
    write(src, read(src) + "\nnew point\n")
    write(extraction(root, "ch1/intro-NEW.md"), extraction_text("sources/ch1/1 intro.md", "1", 7, "ch1/1-intro.md", stamped=False))
    rc, y = sync(root, "--stamp")
    check("stamp: a re-extraction written to a new file takes over the path the plan references",
          y.get("adopted") == [{"from": "ch1/intro-NEW.md", "to": "ch1/1-intro.md"}] and not os.path.exists(extraction(root, "ch1/intro-NEW.md"))
          and "## U7 " in read(extraction(root, "ch1/1-intro.md")) and "extraction.duplicate" not in codes(y)
          and "extraction.outdated" not in codes(y), y)


def t_structure():
    """A page may contain nothing the plan does not know, in the plan's shape (F2)."""
    root = project("shape")
    edit(draft(root, "2"), '<h2 id="sec-2-3">', '<h2 id="sec-2-9">2.9 หัวข้อที่ถูกลบออกจาก plan แล้ว</h2>\n<p>เนื้อหาเก่า</p>\n<h2 id="sec-2-3">')
    edit(draft(root, "2"), '<h3 id="sec-2-2-1">', '<h3 id="sec-2-2-1">ซ้ำ</h3>\n<h3 id="sec-2-2-1">')
    edit(draft(root, "2"), '<h3 id="sec-2-2-2">2.2.2', '<h2 id="sec-2-2-2">7.7.7')
    text = read(draft(root, "4"))
    a, b = text.index('<h2 id="sec-4-1">'), text.index('<h2 id="sec-4-2">')
    write(draft(root, "4"), text[:a] + text[b:] + text[a:b])
    rc, v = rejected_candidate(root)
    c = set(codes(v))
    check("structure: a section that is not in the plan blocks (stale content cannot stay in the book)", "draft.orphan_section" in c, c)
    check("structure: a repeated anchor blocks", "draft.anchor_dup" in c, c)
    check("structure: heading level and visible number must follow the section id", {"draft.heading_level", "draft.heading_number"} <= c, c)
    check("structure: sections must come in plan order", "draft.section_order" in c, c)
    root = project("shape-order")
    plan = load_plan(root)
    ch2 = plan["chapters"][1]["sections"]
    ch2.insert(1, ch2.pop())                                   # 2.3 moved in front of 2.2
    save_plan(root, plan)
    rc, s = sync(root, "--plan")
    check("plan: numbers out of reading order are reported (plan.order)", "plan.order" in codes(s, "warnings"), s.get("warnings"))


def t_stale():
    """A draft that is older than what it was written from is found mechanically (F3)."""
    root = project("stale")
    build(root)
    edit(extraction(root, "ch3/3-probability.md"), "- teaches: point 5", "- teaches: point 5 — the addition rule now needs disjoint events")
    s = scan(root)
    rc, v = validate(root)
    check("stale: a changed unit marks exactly the section that covers it", s["level"]["write_delta"] == {"3": {"changed": ["3.2"]}}
          and s["level"]["current"] == ["1", "2", "4"], s["level"])
    check("stale: validation flags the outdated brief and draft",
          rc == 1 and sorted(codes(v)) == ["audit.slice", "draft.stale"], codes(v))
    rc, p = sync(root, "--plan")
    sl = json.loads(read(os.path.join(root, ".book-state", "plan", "slices", "ch-3.json")))
    check("plan step: prints the write list and puts it into the chapter's slice", p["write"] == {"3": {"mode": "delta", "changed": ["3.2"], "added": [], "removed": [], "reordered": False}}
          and sl["write"]["changed"] == ["3.2"] and sl["draft"] == ".book-state/drafts/L2/ch-3.html"
          and sl["chapter"]["id"] == "3" and sl["extractions"] == [".book-state/extractions/ch3/3-probability.md"], p.get("write"))
    rc, b = build(root)
    check("stale: building does not hide it", codes(b, "warnings") == ["draft.stale"] and validate(root)[0] == 1, b.get("warnings"))
    touch_draft(root, "3")
    build(root)
    check("stale: once the writer has processed the chapter (stamp rev bumped) the book validates",
          validate(root)[0] == 0 and scan(root)["level"]["write_delta"] == {})
    plan = load_plan(root)
    section(plan, "4.1")["title_th"] = "ชื่อใหม่"
    plan["chapters"][3]["sections"].append({"id": "4.3", "title_th": "หัวข้อใหม่", "priority": "important", "covers": [], "learning_goals": ["concept"]})
    plan["chapters"][1]["sections"] = [x for x in plan["chapters"][1]["sections"] if x["id"] != "2.3"]
    plan["omitted"] = [{"ref": "ext:ch2/2.3-review.md#U2-U4", "state": "omitted_justified", "reason": "outside the teaching scope"}]
    save_plan(root, plan)
    s = scan(root)["level"]["write_delta"]
    c = codes(validate(root)[1])
    check("stale: a retitled, an added and a removed section are told apart",
          s == {"2": {"removed": ["2.3"]}, "4": {"changed": ["4.1"], "added": ["4.3"]}}, s)
    check("stale: the removed section still in the draft is an orphan; the new one is missing", {"draft.stale", "draft.orphan_section", "book.anchor"} <= set(c), c)


def t_scan_lifecycle():
    root = project("scan")
    build(root)
    c = J(run("scan_sources.py", "--commit", root=root))
    s = scan(root)
    check("scan: commit then clean status", c.get("committed") and s["summary"]["unchanged"] == 6 and s["extract"] == [], s["summary"])
    src = os.path.join(root, "sources", "ch4", "4 normal.md")
    write(src, read(src) + "\nextra\n")
    os.rename(os.path.join(root, "sources", "ch1", "1 intro.md"), os.path.join(root, "sources", "ch1", "1 introduction.md"))
    os.remove(os.path.join(root, "sources", "ch2", "2.3 review.md"))
    s = scan(root)
    check("scan: changed / renamed / removed are told apart", s["summary"]["changed"] == 1 and s["summary"]["renamed"] == 1
          and s["summary"]["removed"] == 1, s["summary"])
    check("scan: only the changed file is on the read list; the rename and the removal are state work",
          [x["path"] for x in s["extract"]] == ["sources/ch4/4 normal.md"]
          and s["state"]["renames"] == [{"from": "sources/ch1/1 intro.md", "to": "sources/ch1/1 introduction.md"}]
          and s["state"]["stale"] == ["ch2/2.3-review.md"] and "renumber" not in s["state"], s.get("state"))
    w = codes(validate(root)[1], "warnings")
    check("validate: stale extraction and pending rename are reported", {"extraction.stale", "extraction.rename_pending"} <= set(w), w)
    rc, y = sync(root, "--sources")
    check("sync --sources: remaps the moved source (no re-read) and deletes the removed source's state",
          rc == 0 and [x["to"] for x in y["remapped"]] == ["sources/ch1/1 introduction.md"]
          and y["removedExtractions"] == ["ch2/2.3-review.md"] and not os.path.exists(extraction(root, "ch2/2.3-review.md"))
          and "source: sources/ch1/1 introduction.md" in read(extraction(root, "ch1/1-intro.md")) and "state" not in scan(root), y)
    c = codes(validate(root)[1])
    check("validate: a plan that still covers the removed source is rejected", "plan.covers_ref" in c and "extraction.outdated" in c, c)
    shutil.rmtree(os.path.join(root, "sources"))
    os.makedirs(os.path.join(root, "sources"))
    rc, y = sync(root, "--sources")
    check("sync --sources: refuses to delete everything when sources/ is empty", "refused" in y and os.path.exists(extraction(root, "ch1/1-intro.md")))
    root = project("unsupported")
    for name in ("1 old-deck.ppt", "grades.xlsx", "~$1 intro.docx", ".hidden.md"):
        write(os.path.join(root, "sources", "ch1", name), "x")
    s = scan(root)
    build(root)
    rc, v = validate(root)
    check("unsupported files: reported with a hint, not counted as sources; lock files are ignored",
          [u["path"] for u in s["unsupported"]] == ["sources/ch1/1 old-deck.ppt", "sources/ch1/grades.xlsx"]
          and "PDF" in s["unsupported"][0]["hint"] and s["sourceCount"] == 6 and rc == 0
          and codes(v, "warnings") == ["sources.unsupported", "sources.unsupported"], (s.get("unsupported"), codes(v), codes(v, "warnings")))


def t_renumber():
    """The user renumbers source chapters to insert one: the book follows at zero tokens (F6)."""
    root = project("renum")
    copy_drafts(root, 1)
    edit(draft(root, "2"), '<div class="callout summary">', '<p>ดูต่อที่ <a href="ch-3.html#sec-3-1">3.1</a></p>\n<div class="callout summary">')
    edit(draft(root, "3"), '<div class="callout summary">', '<p>ทบทวน <a href="ch-2.html#sec-2-3">2.3</a></p>\n<div class="callout summary">')
    build(root)
    run("scan_sources.py", "--commit", root=root)
    src = os.path.join(root, "sources")
    os.makedirs(os.path.join(src, "ch5"))
    os.rename(os.path.join(src, "ch4", "4 normal.md"), os.path.join(src, "ch5", "5 normal.md"))
    os.rename(os.path.join(src, "ch3", "3 probability.md"), os.path.join(src, "ch4", "4 probability.md"))
    write(os.path.join(src, "ch3", "3 sampling.md"), "# a new lecture\n")
    write(os.path.join(root, ".book-state", "audits", "audit-1.json"), json.dumps({"id": "A1", "status": "pending_approval", "findings": [
        {"id": "F1", "severity": "major", "type": "clarity", "location": "ch-3.html#sec-3-2", "description": "x", "resolution": "open"},
        {"id": "F2", "severity": "minor", "type": "clarity", "location": "ch-2.html#sec-2-1", "description": "y", "resolution": "open"},
        {"id": "F3", "severity": "minor", "type": "consistency", "location": "ch-4", "description": "z", "resolution": "open"}]}))
    write(os.path.join(root, ".book-state", "audits", "audit-0.json"), json.dumps({"id": "A0", "status": "applied", "findings": [
        {"id": "F1", "location": "ch-3.html#sec-3-1", "resolution": "fixed"}]}))
    s = scan(root)
    check("renumber: the scan derives the chapter shift from the moved files", s["state"].get("renumber") == {"3": "4", "4": "5"}
          and [x["path"] for x in s["extract"]] == ["sources/ch3/3 sampling.md"], s.get("state"))
    rc, y = sync(root, "--sources")
    plan = load_plan(root)
    check("renumber: plan ids, pages and supplement ids follow", rc == 0 and [c["id"] for c in plan["chapters"]] == ["1", "2", "4", "5"]
          and plan["chapters"][2]["page"] == "ch-4.html" and [x["id"] for x in plan["chapters"][2]["sections"]] == ["4.1", "4.2", "4.3"]
          and plan["chapters"][2]["sections"][2]["supplements"][0]["id"] == "S-4.3-a" and plan["idHistory"][0]["map"] == {"3": "4", "4": "5"}, y)
    d4 = read(draft(root, "4"))
    check("renumber: drafts are renamed and rewritten (stamp, anchors, headings, figure and supplement ids)",
          not os.path.exists(draft(root, "3")) and 'chapter="4"' in d4.split("\n")[0] and '<h2 id="sec-4-3">4.3 ' in d4
          and 'data-supplement="S-4.3-a"' in d4 and 'id="fig-4-3-a"' in d4 and "sec-3-" not in d4
          and '<h2 id="sec-5-1">5.1 ' in read(draft(root, "5"))
          and '<a href="ch-4.html#sec-4-1">4.1</a>' in read(draft(root, "2")), d4[:300])
    locs = [f["location"] for f in json.loads(read(os.path.join(root, ".book-state", "audits", "audit-1.json")))["findings"]]
    check("renumber: an open audit report keeps pointing at the same content; closed reports are history",
          locs == ["ch-4.html#sec-4-2", "ch-2.html#sec-2-1", "ch-5"] and y.get("audits_relocated") == ["audit-1.json"]
          and "ch-3.html#sec-3-1" in read(os.path.join(root, ".book-state", "audits", "audit-0.json")), (locs, y.get("audits_relocated")))
    l1 = read(draft(root, "4", 1))
    check("renumber: every level's store follows, including the visible numbers of recall links",
          '<a href="#sec-4-1">4.1</a>' in l1 and "#sec-3-" not in l1 and os.path.isfile(draft(root, "5", 1)), l1[-600:])
    check("renumber: the extraction keeps its file, gets the new source path and chapter",
          'chapter: "4"' in read(extraction(root, "ch3/3-probability.md"))
          and "source: sources/ch4/4 probability.md" in read(extraction(root, "ch3/3-probability.md")))
    s = scan(root)
    check("renumber: no chapter has to be rewritten afterwards", s["level"]["write_full"] == [] and s["level"]["write_delta"] == {}
          and "state" not in s, s["level"])
    rc, v = rejected_candidate(root)
    check("renumber: the unread source prevents publication", codes(v) == ["extraction.missing"]
          and os.path.isfile(page(root, "ch-3.html")), codes(v))
    os.remove(os.path.join(src, "ch3", "3 sampling.md"))
    rc, b = build(root)
    check("renumber: after resolving the missing source, publish the new pages and ID history",
          rc == 0 and b["removed"] == ["ch-3.html"] and book_data(root)["idHistory"] == [{"3": "4", "4": "5"}], b)
    rc, y = sync(root, "--renumber", "2.3=2.4")
    d2 = read(draft(root, "2"))
    check("renumber: a section can be renumbered the same way; links from other chapters follow",
          rc == 0 and '<h2 id="sec-2-4">2.4 ' in d2 and "sec-2-3" not in d2
          and '<a href="ch-2.html#sec-2-4">2.4</a>' in read(draft(root, "4")), y)
    before = read(plan_path(root))
    rc, y = sync(root, "--renumber", "2.1=2.2")
    check("renumber: a map that would collide changes nothing", rc == 1 and codes(y) == ["renumber.collision"] and read(plan_path(root)) == before, y)
    root = project("renum-partial")
    build(root)
    run("scan_sources.py", "--commit", root=root)
    os.makedirs(os.path.join(root, "sources", "ch7"))
    os.rename(os.path.join(root, "sources", "ch2", "2.3 review.md"), os.path.join(root, "sources", "ch7", "7 review.md"))
    s = scan(root)
    check("renumber: moving only part of a chapter is left to the architect", "renumber" not in s["state"]
          and "only part of chapter 2" in s["state"]["renumber_skipped"], s["state"])
    plan = load_plan(root)
    plan["renumber_request"] = ["2.3=2.9"]
    save_plan(root, plan)
    rc, y = sync(root, "--sources", "--plan")
    check("renumber: the architect's renumber_request is applied by the plan step", [x["id"] for x in load_plan(root)["chapters"][1]["sections"]][-1] == "2.9"
          and "renumber_request" not in load_plan(root) and '<h2 id="sec-2-9">2.9 ' in read(draft(root, "2")), y.get("renumbered"))


def t_fuzz():
    """Whatever an agent writes into the state, no script answers with a traceback (F7)."""
    base = project("fuzz-base")
    build(base)

    def case(name, plan=None, raw=None, cfg=None):
        root = os.path.join(TMP, "fuzz-" + name)
        shutil.copytree(base, root)
        if plan:
            p = load_plan(root)
            p = plan(p) or p
            save_plan(root, p)
        for rel, text in (raw or {}).items():
            write(os.path.join(root, rel), text)
        if cfg:
            set_config(root, raw=cfg)
        crashed, statuses = [], []
        for script, args in (("scan_sources.py", ("--status",)), ("build_book.py", ("--check",)),
                             ("sync_state.py", ("--stamp", "--plan")), ("validate_book.py", ())):
            p = run(script, *args, root=root)
            if "Traceback" in p.stderr or "_stdout" in J(p):
                crashed.append(script)
            statuses.append(J(p).get("status"))
        return crashed, statuses

    def put(p, key, value):
        p[key] = value
    shapes = {
        "chapters-null": dict(plan=lambda p: put(p, "chapters", None)),
        "chapters-dict": dict(plan=lambda p: put(p, "chapters", {"1": {}})),
        "plan-list": dict(raw={".book-state/plan/book-plan.json": "[]"}),
        "plan-garbage": dict(raw={".book-state/plan/book-plan.json": "{not json"}),
        "section-string": dict(plan=lambda p: p["chapters"][1]["sections"].append("2.9")),
        "sections-null": dict(plan=lambda p: put(p["chapters"][1], "sections", None)),
        "chapter-string": dict(plan=lambda p: p["chapters"].append("5")),
        "supplements-string": dict(plan=lambda p: put(p["chapters"][1]["sections"][0], "supplements", "S-1")),
        "covers-number": dict(plan=lambda p: put(p["chapters"][1]["sections"][0], "covers", 7)),
        "omitted-string": dict(plan=lambda p: put(p, "omitted", "none")),
        "omitted-items": dict(plan=lambda p: put(p, "omitted", [None, 3, "ext:x#U1", {"ref": 5}])),
        "ids-numeric": dict(plan=lambda p: (put(p["chapters"][0], "id", 1), put(p["chapters"][1]["sections"][0], "id", 2.1))),
        "coverage-list": dict(raw={".book-state/plan/coverage.json": "[]"}),
        "coverage-entries": dict(raw={".book-state/plan/coverage.json": '{"ext:ch1/1-intro.md#U1": "x", "a": null}'},
                                 plan=lambda p: p.pop("omitted")),
        "config-list": dict(raw={"book.config.json": "[]"}),
        "config-strings": dict(cfg={"content": {"level": "two"}, "pipeline": {"models": "opus", "max_parallel_agents": "many"}}),
        "manifest-garbage": dict(raw={".book-state/manifest.json": '{"files": {"a": "b", "c": {"sha256": 5}}}'}),
        "ledger-garbage": dict(raw={".book-state/drafts/L2/inputs.json": '{"chapters": {"2": "x", "3": {"sections": []}}}'}),
        "extraction-empty": dict(raw={".book-state/extractions/ch1/1-intro.md": ""}),
        "extraction-binary": dict(raw={".book-state/extractions/ch1/1-intro.md": "---\nsource: [\nunits: x\n---\n## U0\n## Ux\n## U1 [p.-3] ((critical\n- keys:\n- flags: |||\n"}),
        "audit-garbage": dict(raw={".book-state/audits/audit-2.json": "[1,2]", ".book-state/audits/audit-x.json": "{}"}),
    }
    bad = {name: case(name, **kw)[0] for name, kw in shapes.items()}
    check(f"robustness: {len(shapes)} malformed states x 4 scripts end in a JSON report, never a traceback",
          not any(bad.values()), {k: v for k, v in bad.items() if v})
    crashed, statuses = case("shape-code", plan=lambda p: p["chapters"][1]["sections"].append("2.9"))
    v = J(run("validate_book.py", root=os.path.join(TMP, "fuzz-shape-code")))
    check("robustness: a malformed plan becomes plan.shape, routed to the architect like any plan problem",
          "plan.shape" in codes(v) and v["status"] == "FAIL", codes(v))
    many = os.path.join(TMP, "fuzz-many")
    shutil.copytree(base, many)
    p = load_plan(many)
    for ch in p["chapters"]:
        for s in ch["sections"]:
            s["covers"] = []
    save_plan(many, p)
    v = J(run("validate_book.py", root=many))
    full = json.loads(read(os.path.join(many, ".book-state", "validate-report.json")))
    check("validate: the console report stays short and counts by code; the file is complete",
          len(v["problems"]) <= 40 and v["problemCodes"].get("coverage.gap") == 6 and full["problemCount"] == len(full["problems"]), v["problemCodes"])


def tiny_pptx(path, slides):
    """A minimal .pptx written with the standard library: one text shape per slide."""
    import zipfile
    P = "http://schemas.openxmlformats.org/presentationml/2006/main"
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    REL = "http://schemas.openxmlformats.org/package/2006/relationships"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("ppt/presentation.xml", f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>' + "".join(
            f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(slides))) + "</p:sldIdLst></p:presentation>")
        z.writestr("ppt/_rels/presentation.xml.rels", f'<Relationships xmlns="{REL}">' + "".join(
            f'<Relationship Id="rId{i + 1}" Type="{R}/slide" Target="slides/slide{i + 1}.xml"/>' for i in range(len(slides)))
            + "</Relationships>")
        for i, text in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree><p:sp><p:txBody>'
                       f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>")


def slide_extraction(root, rel, source, slides, stamped_sha=None, extractor=None):
    lines = ["---", f"source: {source}"]
    if stamped_sha:
        lines.append(f"sha256: {stamped_sha}")
    lines.append('chapter: "2"')
    if extractor:
        lines.append(f"extractor: {extractor}")
    lines += ["---", "", "# Units", ""]
    for n, s in enumerate(slides, 1):
        lines += [f"## U{n} [s.{s}] (important) slide {s}", "- teaches: x", ""]
    write(extraction(root, rel), "\n".join(lines) + "# Key verbatim\n\nnone\n")


def t_office():
    """Nothing a slide or a page says is dropped without a trace (F1)."""
    import hashlib
    root = project("office")
    deck, notes = "sources/ch2/2.4 deck.pptx", "sources/ch2/2.5 notes.docx"
    shutil.copyfile(os.path.join(FIX, "office", "deck.pptx"), os.path.join(root, *deck.split("/")))
    shutil.copyfile(os.path.join(FIX, "office", "notes.docx"), os.path.join(root, *notes.split("/")))
    s = scan(root)
    check("office: the scan asks for pre-extraction first", s["office"]["refresh"] == [deck, notes], s.get("office"))
    j = J(run("extract_office.py", "--all", root=root))
    by = {e["path"]: e for e in j.get("extracted", [])}
    d = read(os.path.join(root, by[deck]["cache"])) if deck in by else ""
    n = read(os.path.join(root, by[notes]["cache"])) if notes in by else ""
    check("office/pptx: an equation inside a text box PowerPoint wraps in AlternateContent is read with its sentence",
          "- Definition: [math: s^2=(∑_(i=1)^n ((x_i−x̅))^2)/(n−1)] for a sample of size n" in d, d[:900])
    check("office/pptx: SmartArt text, chart data, table cells, notes, alt text, line breaks, groups and hidden slides are kept",
          "[smartart] items in document order (arrows/layout are not extracted): Collect data | Summarise | Decide" in d
          and "- standard deviation: A=0.71, B=6.32" in d and "| B | 10 | 6.32 |" in d
          and "> notes: Stress that IQR ignores the tails." in d and "[picture, alt text] box plot of the two data sets" in d
          and "- first line\n  second line" in d and "- grouped note one" in d and "## Slide 4 (hidden in the slide show)" in d, d)
    check("office/pptx: what cannot become text is marked in place and counted in the header",
          "[visual] 1 picture(s) on this slide are NOT extracted" in d and "extractor: 3 | slides: 4 | equations: 1" in d.split("\n")[0]
          and by[deck]["stats"]["wrapped"] == 1 and by[deck]["recovered"] == 4, d.split("\n")[0])
    check("office/docx: inline and display equations, equations in table cells, outline-level headings and list items are kept",
          "The sample variance is [math: s^2=" in n and "[math: σ=√(σ^2)]" in n and "| sample | divide by [math: n−1] |" in n
          and "### Summary" in n and "- First reason" in n and "## 2.2 Variance and standard deviation" in n, n)
    j2 = J(run("extract_office.py", "--all", root=root))
    s = scan(root)
    check("office: cached by content hash and extractor version; the scan then knows the slide count",
          j2["cached"] == 2 and not j2["extracted"] and "office" not in s
          and [x.get("slides") for x in s["extract"] if x["path"] == deck] == [4], (j2, s["extract"]))
    def file_sha(rel):
        with open(os.path.join(root, *rel.split("/")), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    sha = file_sha(deck)
    # reading to the end is checked mechanically: 4 slides, units for 2
    slide_extraction(root, "ch2/2.4-deck.md", deck, [1, 2])
    rc, y = sync(root, "--stamp")
    check("truncation: an extraction that stops at slide 2 of 4 blocks (extraction.truncated)",
          "extraction.truncated" in codes(y) and "slides: 4" in read(extraction(root, "ch2/2.4-deck.md")), codes(y))
    slide_extraction(root, "ch2/2.4-deck.md", deck, [1, 2, 4])
    rc, y = sync(root, "--stamp")
    check("truncation: a skipped slide in the middle is put before the auditor (extraction.locator_gap)",
          "extraction.truncated" not in codes(y) and "extraction.locator_gap" in codes(y, "warnings"), (codes(y), codes(y, "warnings")))
    slide_extraction(root, "ch2/2.4-deck.md", deck, [1, 2, 3, 4])
    rc, y = sync(root, "--stamp")
    text = read(extraction(root, "ch2/2.4-deck.md"))
    check("stamp: a fresh office extraction records the extractor it was read with", "extractor: 3" in text and "units: 4" in text
          and "extraction.truncated" not in codes(y) and "extraction.locator_gap" not in codes(y, "warnings"), text[:200])
    # upgrading a v11.0 project: only sources that actually lost content are read again
    plain = "sources/ch2/2.6 plain.pptx"
    tiny_pptx(os.path.join(root, *plain.split("/")), ["only plain text", "second slide"])
    run("extract_office.py", "--all", root=root)
    psha = file_sha(plain)
    slide_extraction(root, "ch2/2.6-plain.md", plain, [1, 2], stamped_sha=psha)
    slide_extraction(root, "ch2/2.4-deck.md", deck, [1, 2, 3, 4], stamped_sha=sha)
    for h in (sha, psha):                                        # what v11.0 left behind: no extractor field
        cache = os.path.join(root, ".book-state", "extracted-office", h[:12] + ".md")
        write(cache, f"<!-- source: x | sha256: {h} -->\n\n# PPTX extraction\n\n## Slide 1\n- text only\n")
    s = scan(root)
    j = J(run("extract_office.py", "--all", root=root))
    s2 = scan(root)
    check("upgrade: v11.0 caches are refreshed; a deck whose equations/SmartArt were dropped goes back on the read list, a plain one does not",
          set(s["office"]["refresh"]) == {deck, plain} and all(e["upgraded_from_v1"] for e in j["extracted"])
          and [(x["path"], x["reason"]) for x in s2["extract"] if x["path"] in (deck, plain)] == [(deck, "office_recovered")], (s.get("office"), s2["extract"]))
    sync(root, "--stamp")
    check("upgrade: the stamp marks the plain deck as verified and leaves the lossy one open",
          "extractor: 3" in read(extraction(root, "ch2/2.6-plain.md")) and "extractor" not in read(extraction(root, "ch2/2.4-deck.md"))
          and [x["reason"] for x in scan(root)["extract"] if x["path"] == deck] == ["office_recovered"])
    broken = "sources/ch2/2.7 broken.docx"
    write(os.path.join(root, *broken.split("/")), "not a zip")
    p = run("extract_office.py", "--all", root=root)
    check("office: an unreadable file is reported, not a crash", p.returncode == 0 and [f["path"] for f in J(p)["failed"]] == [broken]
          and "Traceback" not in p.stderr, p.stdout[-300:])
    item = [x for x in scan(root)["extract"] if x["path"] == broken][0]
    check("office: the analyst of a file that could not be pre-extracted gets no file to read", "read" not in item and item["reason"] == "new", item)
    write(extraction(root, "ch2/2.7-broken.docx.md"), f"---\nsource: {broken}\nchapter: \"2\"\n---\n\n# Error\n\nnot an Office file\n")
    sync(root, "--stamp")
    s = scan(root)
    check("errors: an unreadable source is recorded, warned about and not tried again as long as it is the same file",
          broken in s["extraction_errors"] and broken not in [x["path"] for x in s["extract"]]
          and "extraction.error" in codes(validate(root)[1], "warnings"), s.get("extraction_errors"))
    shutil.copyfile(os.path.join(FIX, "office", "notes.docx"), os.path.join(root, *broken.split("/")))
    run("extract_office.py", "--all", root=root)
    check("errors: once the user replaces the file it goes back on the read list",
          [(x["reason"], "read" in x) for x in scan(root)["extract"] if x["path"] == broken] == [("changed", True)])


def t_evidence():
    """Mechanical evidence that meaning-critical items survive at every level (D1)."""
    for level in (2, 1):
        root = project(f"evidence-{level}", level)
        edit(draft(root, "4", level), '<p class="where">', "<p>")
        edit(draft(root, "2", level), "(median)", "(med.)")
        edit(draft(root, "2", level), '<ol class="steps">', '<ul class="steps">')
        text = read(draft(root, "2", level))
        i = text.index('<ul class="steps">')
        write(draft(root, "2", level), text[:i] + text[i:].replace("</ol>", "</ul>", 1))
        edit(draft(root, "4", level), '<div class="callout summary">',
             '<p><strong>ค่าแปรปรวน</strong> (variance) ถูกเรียกอีกชื่อหนึ่งในบทนี้</p>\n<div class="callout summary">')
        build(root)
        rc, v = validate(root)
        w = {x["code"]: x["detail"] for x in v["warnings"]}
        check(f"evidence L{level}: a formula without its symbol meanings, a missing key term, missing steps and a renamed term are reported",
              rc == 0 and {"formula.where_missing", "content.key_missing", "level.steps_missing", "terms.inconsistent"} <= set(w)
              and "'median'" in w.get("content.key_missing", "") and "1 of 2" in w.get("formula.where_missing", "")
              and "variance" in w.get("terms.inconsistent", ""), (codes(v), w))
    edit(draft(root, "4", 1), '<div class="callout formula">', '<div class="callout formula" data-symbols="above">')
    build(root)
    check("evidence: a formula may state that its symbols were defined earlier (data-symbols)",
          "formula.where_missing" not in codes(validate(root)[1], "warnings"))


def user_decision(root, message, event="UserPromptSubmit"):
    # Fixture input to the installed hook contract, never a real Codex session.
    result = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(SCRIPTS, "decision.py")],
                            input=json.dumps({"hook_event_name": event, "cwd": root, "prompt": message}),
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr


def t_audit_merge():
    root = project("audit")
    build(root)
    adir = os.path.join(root, ".book-state", "audits")
    check("audit: the scan names the next audit number and a per-chapter spot-check budget",
          scan(root)["audit"] == {"latest": 0, "next": 1, "review_chapters": ["1", "2", "3", "4"],
                                  "spot_checks": {"1": 3, "2": 3, "3": 2, "4": 2}}, scan(root)["audit"])
    write(os.path.join(adir, "audit-1.part-ch-1.json"), json.dumps({"mode": "chapter", "chapter": "1", "level": 2, "findings": []}))
    write(os.path.join(adir, "audit-1.part-ch-2.json"), json.dumps({"mode": "chapter", "chapter": "2", "level": 2, "sourceReads": [
        {"file": "sources/ch2/2.2 dispersion.md", "loc": "§7", "why": "sample a critical formula"}], "findings": [
        {"severity": "minor", "type": "clarity", "location": "ch-2.html#sec-2-1", "description": "wordy", "suggested_fix": "compress"},
        {"severity": "critical", "type": "extraction", "location": "ch-2.html#sec-2-2-2", "source": "sources/ch2/2.2 dispersion.md §7",
         "description": "the extraction has n where the source has n − 1", "suggested_fix": "re-extract U7"}]}))
    write(os.path.join(adir, "audit-1.part-ch-4.json"), json.dumps({"mode": "chapter", "chapter": "4", "level": 2, "findings": []}))
    write(os.path.join(adir, "audit-1.part-cross.json"), "{broken")
    check("audit: while parts exist the next number does not move", scan(root)["audit"]["next"] == 2)
    rc, y = sync(root, "--merge-audit", "--expect", "1", "2", "3", "cross", "--mode", "full")
    rep = json.loads(read(os.path.join(adir, "audit-1.json")))
    sev = [f["severity"] for f in rep["findings"]]
    check("audit merge: one report, findings numbered by severity, source reads kept, parts removed",
          rc == 0 and rep["id"] == "A1" and rep["status"] == "pending_approval" and rep["mode"] == "full" and rep["level"] == 2
          and sev == ["critical", "critical", "critical", "minor"] and [f["id"] for f in rep["findings"]] == ["F1", "F2", "F3", "F4"]
          and len(rep["sourceReads"]) == 1 and sorted(os.listdir(adir)) == ["audit-1.json"]
          and all(f["resolution"] == "open" for f in rep["findings"]), rep)
    check("audit merge: a part that is missing or unreadable becomes a critical finding — never a silent skip",
          sum("not audited" in f["description"] for f in rep["findings"]) == 2
          and any(f["type"] == "extraction" and f.get("source") for f in rep["findings"]), [f["description"] for f in rep["findings"]])
    check("audit merge: prints the summary the orchestrator shows", y["audit"]["summary"] == {"critical": 3, "major": 0, "minor": 1}
          and len(y["audit"]["findings"]) == 4 and y["audit"]["findings"][0].startswith("F1 critical "), y.get("audit"))
    check("audit: the scan reports the latest report and its status", scan(root)["audit"]["latest"] == 1
          and scan(root)["audit"]["status"] == "pending_approval" and scan(root)["audit"]["next"] == 2)
    # F7: a newer audit of other chapters must not bury what is still open
    write(os.path.join(adir, "audit-2.part-ch-4.json"), json.dumps({"mode": "chapter", "chapter": "4", "level": 2, "findings": []}))
    rc, y = sync(root, "--merge-audit", "--mode", "scope")
    rep = json.loads(read(os.path.join(adir, "audit-2.json")))
    old = json.loads(read(os.path.join(adir, "audit-1.json")))
    check("audit merge: open findings of an earlier report that were not re-examined are carried into the new one",
          rep["status"] == "pending_approval" and rep["scope"] == ["4"] and rep["mode"] == "scope" and y["audit"]["carried"] == 4
          and sorted(f["carried_from"] for f in rep["findings"]) == ["A1/F1", "A1/F2", "A1/F3", "A1/F4"]
          and old["status"] == "superseded" and old["superseded_by"] == "A2" and y["superseded"] == ["A1"]
          and "[carried from A1/" in y["audit"]["findings"][0], (rep, y))
    s = scan(root)["audit"]
    check("audit: the scan reports the level and the number of open findings of the latest report",
          s["latest"] == 2 and s["status"] == "pending_approval" and s["level"] == 2 and s["open"] == 4, s)
    for label in ("ch-1", "ch-2", "ch-3", "ch-4", "cross"):
        write(os.path.join(adir, f"audit-3.part-{label}.json"), json.dumps({"mode": "cross" if label == "cross" else "chapter", "chapter": label[3:] if label != "cross" else None, "level": 2, "findings": [], "prior": [
            {"id": f["id"], "resolution": "fixed"} for f in rep["findings"] if f["part"] == label]}))
    write(os.path.join(adir, "audit-2.part-ch-9.json"), "{}")                     # left behind by an abandoned audit
    check("audit: simultaneous rounds require selection", codes(sync(root, "--merge-audit")[1]) == ["audit.pending_parts"])
    rc, y = sync(root, "--merge-audit", "--audit", "3", "--mode", "full", "--expect", "1", "2", "3", "4", "cross")
    rep = json.loads(read(os.path.join(adir, "audit-3.json")))
    check("audit merge: what the new auditors report fixed is not carried; a clean full audit closes the old report",
          rep["status"] == "clean" and y["audit"]["carried"] == 0 and rep["scope"] == "book" and len(y["audit"]["closed_prior"]) == 4
          and json.loads(read(os.path.join(adir, "audit-2.json")))["status"] == "superseded", (rep, y))
    check("audit merge: preserve the other round unchanged",
          y.get("preserved_parts") == ["audit-2.part-ch-9.json"] and scan(root)["audit"]["next"] == 4
          and read(os.path.join(adir, "audit-2.part-ch-9.json")) == "{}", y)
    os.remove(os.path.join(adir, "audit-2.part-ch-9.json"))
    # recheck: the auditor reports in a part file; the script edits the report
    write(os.path.join(adir, "audit-4.part-ch-1.json"), json.dumps({"mode": "chapter", "chapter": "1", "level": 2, "findings": [
        {"severity": "major", "type": "accuracy", "location": "ch-1.html#sec-1", "description": "a", "suggested_fix": "b"},
        {"severity": "minor", "type": "clarity", "location": "ch-1.html#sec-1", "description": "c", "suggested_fix": "d"}]}))
    sync(root, "--merge-audit", "--mode", "scope")
    set_config(root, level=1)
    rc, y = sync(root, "--set-audit", "approved")
    rc3, y3 = sync(root, "--set-audit", "approved", "--audit", "4")
    check("audit gate: a report made at another summary level cannot be approved (its findings point at other drafts)",
          rc == 1 and codes(y) == ["audit.status"] and "level-1 edition" in y["problems"][0]["detail"]
          and rc3 == 1 and codes(y3) == ["audit.level"]
          and json.loads(read(os.path.join(adir, "audit-4.json")))["status"] == "pending_approval", (y, y3))
    set_config(root, level=2)
    user_decision(root, "แก้ A4-B1 ทั้งหมด")
    rc, y = sync(root, "--set-audit", "approved", "--confirm", "A4-B1")
    check("audit gate: approving is a script call", rc == 0 and y["audit"]["status"] == "approved" and y["audit"]["open"] == 2, y)
    write(os.path.join(adir, "audit-4.part-recheck.json"), json.dumps({"mode": "recheck", "level": 2, "batch": "A4-B1", "results": [
        {"id": "F1", "resolution": "fixed"}, {"id": "F2", "resolution": "still_open", "note": "still wordy"}, {"id": "F9", "resolution": "fixed"}],
        "findings": [{"severity": "major", "type": "accuracy", "location": "ch-1.html#sec-1", "description": "the fix dropped a condition", "suggested_fix": "restore it"}]}))
    rc, y = sync(root, "--merge-audit")
    rep = json.loads(read(os.path.join(adir, "audit-4.json")))
    res = {f["id"]: f["resolution"] for f in rep["findings"]}
    check("recheck: results are applied by the script; a fix-introduced finding is appended; the report is pending again",
          rc == 0 and res == {"F1": "fixed", "F2": "still_open", "F3": "open"} and rep["status"] == "pending_approval"
          and y["audit"]["recheck"] == {"fixed": ["F1"], "still_open": ["F2"], "new": ["F3"]} and len(y["audit"]["findings"]) == 2
          and rep["findings"][2]["introduced_by_fix"] and codes(y, "warnings") == ["audit.recheck_id"]
          and not os.path.exists(os.path.join(adir, "audit-4.part-recheck.json")), (rep, y))
    user_decision(root, "แก้ A4-B2 ทั้งหมด")
    sync(root, "--set-audit", "approved", "--confirm", "A4-B2")
    write(os.path.join(adir, "audit-4.part-recheck.json"), json.dumps({"mode": "recheck", "level": 2, "batch": "A4-B2", "results": [{"id": "F2", "resolution": "fixed"}, {"id": "F3", "resolution": "fixed"}]}))
    rc, y = sync(root, "--merge-audit")
    check("recheck: when nothing is open any more the report is applied", y["audit"]["status"] == "applied" and y["audit"]["findings"] == [], y)
    rc, y = sync(root, "--set-audit", "declined")
    check("audit gate: a status that makes no sense is refused", rc == 1 and codes(y) == ["audit.status"], y)
    write(os.path.join(adir, "audit-5.part-cross.json"), json.dumps({"mode": "cross", "level": 2, "findings": [
        {"severity": "minor", "type": "consistency", "location": "book", "description": "x", "suggested_fix": "y"}]}))
    sync(root, "--merge-audit", "--mode", "scope")
    rc, y = sync(root, "--set-audit", "declined")
    rc2, y2 = sync(root, "--set-audit", "pending_approval")
    check("audit gate: declining and reopening are script calls too", rc == 0 and y["audit"]["status"] == "declined"
          and rc2 == 0 and scan(root)["audit"]["status"] == "pending_approval", (y, y2))
    # nothing may edit a draft while an audit runs
    built = project("audit-edit")
    build(built)
    bdir = os.path.join(built, ".book-state", "audits")
    write(os.path.join(bdir, "audit-1.part-ch-2.json"), json.dumps({"mode": "chapter", "chapter": "2", "level": 2, "findings": []}))
    touch_draft(built, "2")
    rc, y = sync(built, "--merge-audit", "--mode", "scope")
    check("audit merge: draft change invalidates the part and preserves evidence",
          rc == 1 and "audit.snapshot" in codes(y) and os.path.exists(os.path.join(bdir, "audit-1.part-ch-2.json")), y)
    rc, y = sync(root, "--merge-audit")
    check("audit merge: nothing to merge is an error, not an empty report", rc == 1 and codes(y) == ["audit.no_parts"], y)


def tiny_docx(path, body, parts=None):
    """A minimal .docx written with the standard library."""
    import zipfile
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
        for name, xml in (parts or {}).items():
            z.writestr(name, xml.replace("{W}", W))


def line_extraction(root, rel, source, spans, chapter="4"):
    lines = ["---", f"source: {source}", f'chapter: "{chapter}"', "---", "", "# Units", ""]
    for n, span in enumerate(spans, 1):
        lines += [f"## U{n} [{span}] (important) block {n}", "- teaches: x", ""]
    write(extraction(root, rel), "\n".join(lines) + "# Key verbatim\n\nnone\n")


def t_v112():
    """What an audit of v11.1.0 reproduced (F1–F8): each case now blocks or is reported."""
    sys.path.insert(0, SCRIPTS)
    import kitlib
    # F6 — the ledger proves that the plan accounts for a unit, not that the draft contains it
    root = project("empty-section")
    text = read(draft(root, "3"))
    a, b = text.index("</h2>", text.index('id="sec-3-2"')) + 5, text.index('<h2 id="sec-3-3"')
    write(draft(root, "3"), text[:a] + "\n" + text[b:])
    rc, v = rejected_candidate(root)
    check("content: a section that covers units but is only a heading blocks (draft.section_empty)",
          rc == 1 and codes(v) == ["draft.section_empty"] and "3.2" in v["problems"][0]["detail"], v.get("problems"))
    write(draft(root, "3"), text[:a] + "\n<p>กฎการบวกและกฎการคูณ ดูตัวอย่างในหนังสือเรียนประกอบ</p>\n" + text[b:])
    build(root)
    rc, v = validate(root)
    check("content: a section with a line or two for four units is put before the auditor (content.section_thin)",
          rc == 0 and codes(v, "warnings") == ["content.section_thin"] and "3.2 (4 units" in v["warnings"][0]["detail"], v.get("warnings"))
    for level in (1, 2):
        ok = project(f"dense-{level}", level)
        build(ok)
        rc, v = validate(ok)
        check(f"content: the level-{level} sample has no empty or thin section (chapter summary and navigation do not count as content)",
              rc == 0 and not v["problems"] and "content.section_thin" not in codes(v, "warnings"), (v.get("problems"), v.get("warnings")))
    one = project("dotless-empty")
    t1 = read(draft(one, "1"))
    write(draft(one, "1"), t1.split("\n", 1)[0] + '\n<div class="callout summary"><ul><li>สรุปยาวพอสมควรเพื่อทดสอบว่าไม่ถูกนับเป็นเนื้อหา</li></ul></div>\n')
    _, v = rejected_candidate(one)
    check("content: in a chapter without subsections the summary box alone is not content either",
          codes(v) == ["draft.section_empty"], v.get("problems"))

    # F1 — text sources: was the file read to its last line?
    root = project("long-text")
    long_md = "sources/ch4/4.3 long.md"
    write(os.path.join(root, *long_md.split("/")), "# Long\n" + "\n".join(f"- fact {i}" for i in range(1, 3001)) + "\n")
    item = [x for x in scan(root)["extract"] if x["path"] == long_md][0]
    check("scan: a text source comes with its line count", item.get("lines") == 3001 and "read" not in item, item)
    line_extraction(root, "ch4/4.3-long.md", long_md, ["l.1-1000", "l.1001-2000"])
    rc, y = sync(root, "--stamp")
    check("truncation: a text extraction that stops at line 2000 of 3001 blocks (extraction.truncated)",
          rc == 1 and codes(y) == ["extraction.truncated"] and "line 2000" in y["problems"][0]["detail"]
          and "lines: 3001" in read(extraction(root, "ch4/4.3-long.md")), y)
    line_extraction(root, "ch4/4.3-long.md", long_md, ["l.1-1000", "l.1500-3001"])
    rc, y = sync(root, "--stamp")
    check("truncation: lines nobody located in the middle of a text source are put before the auditor",
          rc == 0 and codes(y, "warnings") == ["extraction.locator_gap"] and "1001–1499" in y["warnings"][0]["detail"], y)
    line_extraction(root, "ch4/4.3-long.md", long_md, ["§1", "§2"])
    rc, y = sync(root, "--stamp")
    check("truncation: a long text source without line locators is reported as unverified, never passed in silence",
          rc == 0 and codes(y, "warnings") == ["extraction.length_unverified"], y)
    line_extraction(root, "ch4/4.3-long.md", long_md, ["l.1-1500", "lines 1501–3001"])
    rc, y = sync(root, "--stamp")
    check("truncation: a text source read to its last line passes; short sources need no line locators",
          rc == 0 and not y["warnings"], y)

    # F2 — PDF pages without pypdf/pdfinfo, and an honest "unknown"
    pdf = os.path.join(root, "sources", "ch4", "4.4 slides.pdf")
    tiny_pdf(pdf, 37)
    check("pdf: the page count is read with the standard library when no PDF reader is installed", kitlib.pdf_pages_stdlib(pdf) == 37)
    with open(pdf, "ab") as f:
        f.write(b"\n99 0 obj\n<< /Type /Page >>\nendobj\n")                    # an orphaned page object: two readings disagree
    check("pdf: when two readings of the file disagree the count is unknown, not guessed", kitlib.pdf_pages_stdlib(pdf) is None)
    with open(pdf, "wb") as f:
        f.write(b"%PDF-1.4\nnot really a pdf\n")
    lines = ["---", "source: sources/ch4/4.4 slides.pdf", 'chapter: "4"', "---", "", "# Units", "", "## U1 [p.1-20] (important) x", "- teaches: x", ""]
    write(extraction(root, "ch4/4.4-slides.pdf.md"), "\n".join(lines) + "# Key verbatim\n\nnone\n")
    rc, y = sync(root, "--stamp")
    check("pdf: an unknown page count is a warning the auditor must judge (extraction.length_unverified)",
          "extraction.length_unverified" in codes(y, "warnings") and "extraction.truncated" not in codes(y), y)

    # F3 — a draft is fingerprinted with what its writer was handed, not with what the inputs are at build time
    root = project("briefing")
    shutil.rmtree(os.path.join(root, ".book-state", "drafts", "L2"))
    rc, p = sync(root, "--plan")
    copy_drafts(root, 2)                                                           # the writers finish; no build yet
    for cid in "1234":
        touch_draft(root, cid)
    edit(extraction(root, "ch3/3-probability.md"), "- teaches: point 5", "- teaches: point 5 — now needs disjoint events")
    rc, p2 = sync(root, "--plan")
    check("briefing: a draft written before a build, whose inputs changed afterwards, is found stale (was: silently current)",
          set(p["write"]) == {"1", "2", "3", "4"} and p2["write"] == {"3": {"mode": "delta", "changed": ["3.2"], "added": [], "removed": [], "reordered": False}}
          and p2["current"] == ["1", "2", "4"], (p.get("write"), p2.get("write")))
    rc, b = build(root)
    check("briefing: the build does not adopt the new inputs for the old draft", codes(b, "warnings") == ["draft.stale"]
          and rc == 1 and "draft.stale" in codes(b, "errors"), b.get("warnings"))
    touch_draft(root, "3")
    build(root)
    check("briefing: once the briefed writer has rewritten the chapter the book validates", validate(root)[0] == 0)
    root = project("untracked-edit")
    build(root)
    edit(extraction(root, "ch3/3-probability.md"), "- teaches: point 5", "- teaches: point 5 — now needs disjoint events")
    touch_draft(root, "3")                                                         # e.g. an audit fix elsewhere in the chapter
    rc, rejected = rejected_candidate(root)
    check("briefing: an edit nobody was briefed for does not bring a stale chapter up to date",
          "draft.stale" in codes(rejected), rejected)
    sync(root, "--plan")
    touch_draft(root, "3")
    build(root)
    check("briefing: plan, write, build — then it is current", validate(root)[0] == 0 and scan(root)["level"]["write_delta"] == {})
    root = project("renumber-briefed")
    build(root)
    edit(extraction(root, "ch3/3-probability.md"), "- teaches: point 5", "- teaches: point 5 — now needs disjoint events")
    sync(root, "--plan")
    rc, y = sync(root, "--renumber", "3=4", "4=5")
    s = scan(root)["level"]
    check("briefing: renumbering neither hides nor invents staleness", rc == 0 and s["write_delta"] == {"4": {"changed": ["4.2"]}}
          and s["current"] == ["1", "2", "5"], (y, s))
    touch_draft(root, "4")
    build(root)
    check("briefing: the briefing follows the renumbered chapter", codes(validate(root)[1]) == [], validate(root)[1].get("problems"))

    # F4 — pictures the kit cannot read are said out loud
    root = project("visuals")
    deck = "sources/ch2/2.4 deck.pptx"
    shutil.copyfile(os.path.join(FIX, "office", "deck.pptx"), os.path.join(root, *deck.split("/")))
    run("extract_office.py", "--all", root=root)
    s = scan(root)
    w = [x for x in validate(root)[1]["warnings"] if x["code"] == "sources.visual_unread"]
    check("visuals: unread pictures of an office source reach the user (scan) and the auditor (validation warning)",
          s["unread_visuals"]["files"] == [{"path": deck, "pictures": 1, "objects": 0}] and len(w) == 1 and "export the file to PDF" in w[0]["detail"], (s.get("unread_visuals"), w))

    # F5 / F8 — endnotes, numbered lists, over-long lines
    root = project("docx3")
    doc = "sources/ch2/2.5 method.docx"
    para = lambda text, ppr="": f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"       # noqa: E731
    num = lambda n: f'<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{n}"/></w:numPr></w:pPr>'   # noqa: E731
    long_th = "ย่อหน้ายาวมากที่ไม่มีการขึ้นบรรทัดใหม่ " * 120
    tiny_docx(os.path.join(root, *doc.split("/")),
              para("Sort the data", num(1)) + para("Take the middle value", num(1)) + para("a remark", num(2))
              + f'<w:p><w:r><w:t>{long_th}</w:t></w:r><w:r><w:endnoteReference w:id="2"/></w:r></w:p>',
              {"word/numbering.xml": '<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>'
                                     '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>'
                                     '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num></w:numbering>',
               "word/endnotes.xml": '<w:endnotes xmlns:w="{W}"><w:endnote w:type="separator" w:id="0"><w:p/></w:endnote>'
                                    '<w:endnote w:id="2"><w:p><w:r><w:t>Bessel correction, see chapter 2</w:t></w:r></w:p></w:endnote></w:endnotes>'})
    j = J(run("extract_office.py", "--all", root=root))
    cache = read(os.path.join(root, j["extracted"][0]["cache"]))
    check("office/docx: a numbered list stays a numbered list, a bulleted one a bulleted one",
          "1. Sort the data" in cache and "1. Take the middle value" in cache and "- a remark" in cache, cache[:600])
    check("office/docx: endnotes are read and marked where they are referenced",
          "[en 2]" in cache and "### Endnotes" in cache and "- [en 2] Bessel correction, see chapter 2" in cache
          and "endnotes: 1" in cache.split("\n")[0], cache[-300:])
    body = cache.split("\n")
    check("office/docx: no line longer than the reading tool takes; nothing but line breaks changed",
          max(len(x) for x in body) <= kitlib.LONG_LINE and "longlines: 1" in body[0]
          and "".join(cache.split()).count("".join(long_th.split())) == 1, max(len(x) for x in body))
    txt = "sources/ch2/2.6 notes.md"
    write(os.path.join(root, *txt.split("/")), "# Notes\n\n" + ("one very long line without a break " * 100) + "\n\n- short\n")
    s = scan(root)
    check("long lines: a text source with over-long lines is pre-extracted like an office file", txt in s["office"]["refresh"], s.get("office"))
    run("extract_office.py", "--all", root=root)
    item = [x for x in scan(root)["extract"] if x["path"] == txt][0]
    copy_text = read(os.path.join(root, *item["read"].split("/"))) if "read" in item else ""
    check("long lines: the analyst is given the wrapped copy and its line count",
          copy_text and max(len(x) for x in copy_text.split("\n")) <= kitlib.LONG_LINE and item["lines"] == len(copy_text.rstrip("\n").split("\n")), item)
    import hashlib
    with open(os.path.join(root, *txt.split("/")), "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    write(extraction(root, "ch2/2.6-notes.md"), f'---\nsource: {txt}\nsha256: {sha}\nchapter: "2"\nunits: 1\n---\n\n# Units\n\n## U1 [§1] (important) x\n- teaches: x\n\n# Key verbatim\n\nnone\n')
    check("long lines: a source that was read before its lines were wrapped goes back on the read list once",
          [x["reason"] for x in scan(root)["extract"] if x["path"] == txt] == ["long_lines"], scan(root)["extract"])
    write(extraction(root, "ch2/2.6-notes.md"), f'---\nsource: {txt}\nchapter: "2"\n---\n\n# Units\n\n## U1 [l.1-9] (important) x\n- teaches: x\n\n# Key verbatim\n\nnone\n')
    sync(root, "--stamp")
    check("long lines: re-read from the wrapped copy, it is stamped and leaves the read list",
          "extractor: 3" in read(extraction(root, "ch2/2.6-notes.md")) and txt not in [x["path"] for x in scan(root)["extract"]],
          read(extraction(root, "ch2/2.6-notes.md"))[:200])

    # the spot-check budget is a budget
    root = project("budget")
    set_config(root, raw={"audit": {"max_source_spot_checks": 3}})
    check("audit: max_source_spot_checks is shared out, not multiplied (4 chapters, budget 3 -> 3 checks)",
          scan(root)["audit"]["spot_checks"] == {"1": 1, "2": 1, "3": 1, "4": 0}, scan(root)["audit"])


def t_v113():
    """v11.3 — audit findings G1–G8: every reproduction case of the audit is a negative test here."""
    sys.path.insert(0, SCRIPTS)
    import kitlib

    def parts(root, n, labels, level, findings=None, prior=None):
        adir = os.path.join(root, ".book-state", "audits")
        for label in labels:
            body = {"mode": "cross" if label == "cross" else "chapter", "level": level, "findings": (findings or {}).get(label, [])}
            if label != "cross":
                body["chapter"] = label[3:]
            if prior and label in prior:
                body["prior"] = prior[label]
            write(os.path.join(adir, f"audit-{n}.part-{label}.json"), json.dumps(body))

    def report(root, n):
        return json.loads(read(os.path.join(root, ".book-state", "audits", f"audit-{n}.json")))

    crit = {"severity": "critical", "type": "accuracy", "location": "ch-2.html#sec-2-2", "description": "defect in the level-2 draft", "suggested_fix": "x"}
    ALL = ["ch-1", "ch-2", "ch-3", "ch-4", "cross"]

    # ---- G1: each level has its own line of audit reports
    root = project("g1")
    build(root)
    parts(root, 1, ALL, 2, {"ch-2": [crit]})
    sync(root, "--merge-audit", "--mode", "full", "--expect", "1", "2", "3", "4", "cross")
    set_config(root, level=1)
    copy_drafts(root, 1)
    sync(root, "--plan")
    build(root)
    parts(root, 2, ALL, 1)
    rc, y = sync(root, "--merge-audit", "--mode", "full", "--expect", "1", "2", "3", "4", "cross")
    s = scan(root)["audit"]
    check("G1: a clean audit of the level-1 edition does not close an open report about the level-2 edition",
          report(root, 1)["status"] == "pending_approval" and report(root, 2)["status"] == "clean" and report(root, 2)["level"] == 1
          and y["audit"]["carried"] == 0 and y.get("other_levels_open") == ["A1 (level 2)"] and "superseded" not in y, y)
    check("G1: the scan describes the report of the configured level and names open findings of the other edition",
          s["latest"] == 2 and s["status"] == "clean" and s["other_levels"] == {"2": {"latest": 1, "status": "pending_approval", "open": 1}}, s)
    parts(root, 3, ["ch-1", "cross"], 1, {"ch-1": [dict(crit, location="ch-1.html#sec-1", description="level-1 defect")]})
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "1", "cross")
    check("G1: a scoped audit of one level never carries findings of the other level into its report",
          y["audit"]["carried"] == 0 and [f["description"] for f in report(root, 3)["findings"]] == ["level-1 defect"], y)
    user_decision(root, "แก้ A3-B1 ทั้งหมด")
    rc, y = sync(root, "--set-audit", "approved", "--confirm", "A3-B1")
    check("G1: approving acts on the report of the configured level", rc == 0 and y["audit"]["report"].endswith("audit-3.json")
          and report(root, 1)["status"] == "pending_approval", y)
    set_config(root, level=2)
    build(root)  # restore the level-2 edition before approving its review
    s = scan(root)["audit"]
    user_decision(root, "แก้ A1-B1 ทั้งหมด")
    rc, y = sync(root, "--set-audit", "approved", "--confirm", "A1-B1")
    check("G1: back at level 2 its finding is still on the table and can be approved",
          s["latest"] == 1 and s["status"] == "pending_approval" and s["open"] == 1 and s["other_levels"]["1"]["latest"] == 3
          and rc == 0 and y["audit"]["report"].endswith("audit-1.json"), (s, y))
    parts(root, 4, ["ch-3"], 1)
    rc, y = sync(root, "--merge-audit", "--mode", "scope")
    check("G1: an audit part made for another level than content.level counts as no audit",
          any("examined the level-1 edition" in f for f in y["audit"]["findings"]), y)

    # ---- G8: re-auditing a part does not drop a finding nobody answered
    root = project("g8")
    build(root)
    parts(root, 1, ALL, 2, {"ch-2": [crit]})
    sync(root, "--merge-audit", "--mode", "full")
    s = scan(root)["audit"]
    check("G8: the scan hands the open findings of each part to the next audit",
          s["prior"] == {"report": ".book-state/audits/audit-1.json", "parts": {"ch-2": ["F1"]}}, s)
    parts(root, 2, ["ch-2", "cross"], 2)
    rc, y = sync(root, "--merge-audit", "--mode", "scope")
    f = report(root, 2)["findings"]
    check("G8: a part audited again without a verdict on an open finding keeps it open, marked as not re-examined",
          y["audit"]["status"] == "pending_approval" and y["audit"]["carried"] == 1 and f[0]["unconfirmed"] is True
          and f[0]["carried_from"] == "A1/F1" and "not re-examined" in y["audit"]["findings"][0], y)
    parts(root, 3, ["ch-2", "cross"], 2, prior={"ch-2": [{"id": "F1", "resolution": "still_open", "note": "still there"}]})
    rc, y = sync(root, "--merge-audit", "--mode", "scope")
    f = report(root, 3)["findings"]
    check("G8: a verdict 'still_open' carries the finding as confirmed", len(f) == 1 and "unconfirmed" not in f[0]
          and f[0]["carried_from"] == "A1/F1" and f[0]["recheck_note"] == "still there", f)
    parts(root, 4, ["ch-2", "cross"], 2, prior={"ch-2": [{"id": "F1", "resolution": "fixed"}]})
    rc, y = sync(root, "--merge-audit", "--mode", "scope")
    check("G8: only a verdict 'fixed' closes it", report(root, 4)["status"] == "clean" and y["audit"]["closed_prior"] == ["A3/F1"]
          and report(root, 3)["findings"][0]["closed_by"] == "A4", y)

    # ---- G6: an interrupted fix batch can be resumed
    root = project("g6")
    build(root)
    parts(root, 1, ["ch-2"], 2, {"ch-2": [crit]})
    sync(root, "--merge-audit", "--mode", "scope")
    user_decision(root, "แก้ A1-B1 ทั้งหมด")
    sync(root, "--set-audit", "approved", "--confirm", "A1-B1")
    s = scan(root)["audit"]
    rc, y = sync(root, "--set-audit", "approved")
    check("G6: a report left 'approved' by an interrupted batch is announced by the scan and can be approved again",
          s["status"] == "approved" and "resumes" in s.get("hint", "") and rc == 0 and "resumed" in y["audit"] and y["audit"]["open"] == 1, (s, y))

    # ---- G2: content after the last located line of a text source
    root = project("g2")
    for total, upto, want in ((2040, 2000, "block"), (6000, 5880, "block"), (100, 96, "warn"), (100, 99, "ok")):
        write(os.path.join(root, "sources", "ch4", "4.9 tail.md"), "".join(f"line {i} with content\n" for i in range(1, total + 1)))
        line_extraction(root, "ch4/4.9-tail.md", "sources/ch4/4.9 tail.md",
                        [f"l.{a}-{min(a + 499, upto)}" for a in range(1, upto + 1, 500)])
        rc, y = sync(root, "--stamp")
        got = ("block" if "extraction.truncated" in codes(y) else "warn" if any(
            w["code"] == "extraction.locator_gap" and "last line" in w["detail"] for w in y["warnings"]) else "ok")
        check(f"G2: {total - upto} content lines after the last located line of a {total}-line file -> {want}", got == want, y)

    # ---- G5: two sources never share one extraction path
    root = project("g5")
    for rel in ("ch5/lecture/slides.md", "ch5/tutorial/slides.md", "ch5/5.1 notes.md", "ch5/5.1 notes.txt"):
        write(os.path.join(root, "sources", *rel.split("/")), f"# {rel}\n- point\n")
    ex = {x["path"]: x["extraction"] for x in scan(root)["extract"]}
    check("G5: sources with the same name in one chapter get different extraction paths",
          len(set(ex.values())) == 4 and ex["sources/ch5/lecture/slides.md"].endswith("ch5/slides.md")
          and ex["sources/ch5/tutorial/slides.md"].endswith("ch5/tutorial-slides.md")
          and ex["sources/ch5/5.1 notes.txt"].endswith("ch5/5.1-notes.txt.md"), ex)
    for src, ext in ex.items():
        write(os.path.join(root, *ext.split("/")), f'---\nsource: {src}\nchapter: "5"\n---\n\n# Units\n\n## U1 [l.1-2] (important) a\n- teaches: a\n\n# Key verbatim\n\nnone\n')
    rc, y = sync(root, "--stamp")
    check("G5: after extraction every one of them has its own file and the paths stay stable",
          "extraction.missing" not in codes(y) and scan(root)["extract"] == [], (codes(y), scan(root)["extract"]))

    # ---- G3: what did not change is neither read nor written again
    root = project("g3")
    build(root)
    ep = extraction(root, "ch2/2.2-dispersion.md")
    text = read(ep)
    for u in range(10, 0, -1):                       # one new unit in front: every old unit moves by one
        text = text.replace(f"## U{u} [§{u}]", f"## U{u + 1} [§{u + 1}]")
    text = text.replace("# Units\n\n", "# Units\n\n## U1 [§1] (important) inserted\n- teaches: something new\n- visual: none\n\n", 1)
    write(ep, text)
    plan = load_plan(root)
    for sid, ref in (("2.2", "#U1-U3"), ("2.2.1", "#U4-U7"), ("2.2.2", "#U8-U10"), ("2.2.2.1", "#U11")):
        section(plan, sid)["covers"] = ["ext:ch2/2.2-dispersion.md" + ref]
    save_plan(root, plan)
    sync(root, "--stamp")
    rc, y = sync(root, "--plan")
    check("G3: units that only moved (new number, new locator) leave their sections current",
          rc == 0 and y["write"] == {"2": {"mode": "delta", "changed": ["2.2"], "added": [], "removed": [], "reordered": False}}, y)

    root = project("g3-migrate")
    build(root)
    lp = os.path.join(root, ".book-state", "drafts", "L2", "inputs.json")
    led = json.loads(read(lp))
    plan_n, ext_idx = kitlib.normalize_plan(load_plan(root))[0], kitlib.extraction_index(root)
    for ch in plan_n["chapters"]:                     # what v11.2 wrote: version-1 fingerprints, no fp/lang/style
        e = led["chapters"][ch["id"]]
        led["chapters"][ch["id"]] = {"draft_sha": e["draft_sha"], "order": e["order"],
                                     "sections": kitlib.chapter_inputs(ch, ext_idx, 1)["sections"]}
    led["chapters"]["2"]["sections"]["2.3"] = "0" * 16          # one section that already was stale
    led["kit"] = "11.2.0"
    write(lp, json.dumps(led))
    rc, v = validate(root)
    rc2, y = sync(root, "--plan")
    check("G3: a v11.2 ledger is carried over — current sections stay current, a stale one stays stale",
          rc == 1 and codes(v) == ["draft.stale"] and "2.3" in v["problems"][0]["detail"]
          and y["write"] == {"2": {"mode": "delta", "changed": ["2.3"], "added": [], "removed": [], "reordered": False}}, (codes(v), y.get("write")))

    root = project("g3-keep")
    src = os.path.join(root, "sources", "ch4", "4.8 keep.md")
    blocks = [[f"block {b} line {i}" for i in range(1, 11)] for b in (1, 2, 3)]
    write(src, "\n".join(sum(blocks, [])) + "\n")
    line_extraction(root, "ch4/4.8-keep.md", "sources/ch4/4.8 keep.md", ["l.1-10", "l.11-20", "l.21-30"])
    sync(root, "--stamp")
    old = read(extraction(root, "ch4/4.8-keep.md"))
    blocks[1][4] = "block 2 line 5 — corrected value"
    write(src, "\n".join(["new heading", "new intro"] + sum(blocks, [])) + "\n")
    item = next(x for x in scan(root)["extract"] if x["path"].endswith("4.8 keep.md"))
    check("G3: for a changed text source the scan proves which units are untouched and where they are now",
          item["reason"] == "changed" and item["previous_units"] == 3
          and item["keep"] == [{"unit": 1, "at": "l.3-12"}, {"unit": 3, "at": "l.23-32"}] and item["read_ranges"] == ["l.1-2", "l.13-22"]
          and "read" not in item, item)
    body = old.split("# Units\n\n")[1].split("# Key verbatim")[0]
    units = {int(m.group(1)): m.group(0) for m in re.finditer(r"## U(\d+) .*?\n(?:- .*\n)+", body)}
    new = ["## U1 [l.1-2] (supporting) heading\n- teaches: intro\n", units[1].replace("## U1 [l.1-10]", "## U2 [l.3-12]"),
           "## U3 [l.13-22] (important) block 2 again\n- teaches: corrected value\n", units[3].replace("## U3 [l.21-30]", "## U4 [l.23-32]")]
    write(extraction(root, "ch4/4.8-keep.md"), '---\nsource: sources/ch4/4.8 keep.md\nchapter: "4"\n---\n\n# Units\n\n' + "\n".join(new) + "\n# Key verbatim\n\nnone\n")
    rc, y = sync(root, "--stamp")
    r = (y.get("reextracted") or [{}])[0]
    check("G3: the stamp reports what the re-extraction kept, moved, replaced in place and added",
          r.get("extraction") == "ch4/4.8-keep.md" and (r["units"], r["kept"]) == (4, 2) and r["moved"] == ["U1 -> U2", "U3 -> U4"]
          and r["new"] == [1] and r["gone"] == [] and r["replaced"] == ["U2 -> U3 (no section)"], y.get("reextracted"))
    deck = os.path.join(root, "sources", "ch4", "4.7 deck.pptx")
    os.makedirs(os.path.dirname(deck), exist_ok=True)
    shutil.copyfile(os.path.join(FIX, "office", "deck.pptx"), deck)
    run("extract_office.py", "--all", root=root)
    sha = kitlib.file_sha256(deck)
    kind, slides, filled = kitlib.source_blocks(root, "sources/ch4/4.7 deck.pptx", sha)
    entry = {"kind": "s", "units": {str(n): [n, n, kitlib._digest(slides[n]), slides[n]] for n in sorted(slides)}}
    same = kitlib.unchanged_units(root, "sources/ch4/4.7 deck.pptx", sha, entry)
    check("G3: slides are compared the same way (a .pptx unit is located by its slides)",
          kind == "s" and len(slides) >= 2 and same and len(same["keep"]) == len(slides) and same["read_ranges"] == []
          and same["keep"][0]["at"] == "s.1", (kind, len(slides), same))

    # ---- G4: settings a writer acts on
    root = project("g4")
    set_config(root, raw={"ui": {"features": {"math_katex_cdn": True, "mermaid_cdn": True}}})
    edit(draft(root, "2"), "</h2>", "</h2>\n<p>ค่าเฉลี่ย \\( \\bar{x} = \\frac{1}{n}\\sum x_i \\)</p>\n<pre><code>\\( shown as code \\)</code></pre>\n"
         "<figure><pre class=\"mermaid\">graph TD; A-->B</pre><figcaption>flow</figcaption></figure>")
    build(root)
    ok_on = validate(root)[0] == 0
    set_config(root, raw={"ui": {"features": {"math_katex_cdn": False, "mermaid_cdn": False}}})
    rc, y = sync(root, "--plan")
    build(root)
    rc, v = validate(root)
    check("G4: TeX and Mermaid in a draft while the feature is off block validation and are listed for the writer",
          ok_on and rc == 1 and sorted(codes(v)) == ["book.render_stale", "draft.mermaid_off", "draft.raw_tex", "draft.stale"]
          and y["write"]["2"]["mode"] == "delta" and y["write"]["2"]["form"] == ["raw_tex", "mermaid_off"]
          and y["write"]["2"]["changed"] == [] and set(y["write"]) == {"2"}, (codes(v), y.get("write")))
    edit(draft(root, "2"), "\\( \\bar{x} = \\frac{1}{n}\\sum x_i \\)", "<em>x̄</em> = Σ<em>x<sub>i</sub></em> / <em>n</em>")
    edit(draft(root, "2"), "<figure><pre class=\"mermaid\">graph TD; A-->B</pre><figcaption>flow</figcaption></figure>", "")
    touch_draft(root, "2")
    build(root)
    check("G4: TeX inside <pre>/<code> is content, not a formula", validate(root)[0] == 0 and sync(root, "--plan")[1]["write"] == {}, codes(validate(root)[1]))
    set_config(root, raw={"content": {"style_notes": "ใช้ภาษาทางการ"}})
    s = scan(root)
    check("G4: a changed audience/style rewrites nothing, but the user is told which chapters keep the old style",
          sync(root, "--plan")[1]["write"] == {} and s["level"]["style_outdated"]["chapters"] == ["1", "2", "3", "4"], s["level"])

    root = project("g4-recall", level=1)
    build(root)
    set_config(root, raw={"content": {"recall_questions": False}})
    build(root)
    check("G4: recall questions switched off are hidden by the build at no token cost",
          ".callout.recall{display:none}" in read(page(root, "assets/theme.css")) and validate(root)[0] == 0
          and sync(root, "--plan")[1]["write"] == {})
    set_config(root, raw={"content": {"recall_questions": True}})
    text = read(draft(root, "3", 1))
    write(draft(root, "3", 1), re.sub(r'<div class="callout recall">.*?</div>\s*', "", text, flags=re.S))
    build(root)
    y = sync(root, "--plan")[1]
    check("G4: switched on, a level-1 chapter without recall questions is listed for its writer",
          ".callout.recall{display:none}" not in read(page(root, "assets/theme.css"))
          and y["write"] == {"3": {"mode": "delta", "changed": [], "added": [], "removed": [], "reordered": False, "form": ["recall_missing"]}}, y.get("write"))

    # ---- G7: a slice never tells a repair to write the whole chapter
    root = project("g7")
    shutil.rmtree(os.path.join(root, ".book-state", "drafts", "L2"))
    sync(root, "--plan")
    sl = os.path.join(root, ".book-state", "plan", "slices", "ch-2.json")
    before = json.loads(read(sl))["write"]
    copy_drafts(root, 2)
    for cid in "1234":
        touch_draft(root, cid)
    build(root)
    check("G7: once a chapter is built its slice no longer says 'write the whole chapter'",
          before == {"mode": "full"} and json.loads(read(sl))["write"] == {"mode": "none"} and validate(root)[0] == 0, before)


def reextract(root, rel, units, source=None, stamped=False):
    """Write the extraction `rel` anew, as an analyst would after a source changed: `units` is the
    new unit list in order — an int n re-uses the text of old unit n verbatim (new number, new
    locator), a string is a new unit with that title. Unstamped unless `stamped`."""
    path = extraction(root, rel)
    old = read(path)
    head = re.search(r"^source: (.+)$", old, re.M).group(1) if source is None else source
    chapter = re.search(r'^chapter: (.+)$', old, re.M).group(1)
    bodies = {int(m.group(1)): m.group(2) for m in re.finditer(r"^## U(\d+) \[[^\]]*\] (.*?)(?=^## U|\Z|^# )", old, re.M | re.S)}
    lines = ["---", f"source: {head}"]
    if stamped:
        sys.path.insert(0, SCRIPTS)
        import kitlib
        lines.append("sha256: " + kitlib.file_sha256(os.path.join(root, *head.split("/"))))
    lines += [f"chapter: {chapter}"] + ([f"units: {len(units)}"] if stamped else []) + ["---", "", "# Units", ""]
    for n, u in enumerate(units, 1):
        if isinstance(u, int):
            lines.append(f"## U{n} [§{n}] " + bodies[u].rstrip() + "\n")
        else:
            lines += [f"## U{n} [§{n}] (important) {u}", f"- teaches: {u}", "- visual: none", ""]
    write(path, "\n".join(lines) + "# Key verbatim\n\nnone\n")


def covers(root, sid, key="covers"):
    return section(load_plan(root), sid).get(key)


def audit_with_finding(root, n=1):
    adir = os.path.join(root, ".book-state", "audits")
    write(os.path.join(adir, f"audit-{n}.part-ch-2.json"), json.dumps({"mode": "chapter", "chapter": "2", "level": 2, "findings": [
        {"severity": "major", "type": "accuracy", "location": "ch-2.html#sec-2-1", "description": "a condition is missing", "suggested_fix": "add it"}]}))
    return sync(root, "--merge-audit", "--mode", "scope", "--expect", "2")


def recheck(root, n, resolution):
    write(os.path.join(root, ".book-state", "audits", f"audit-{n}.part-recheck.json"),
          json.dumps({"mode": "recheck", "level": 2, "batch": f"A{n}-B{scan(root)['audit']['approval']['batches']}", "results": [{"id": "F1", "resolution": resolution}], "findings": []}))
    return sync(root, "--merge-audit")


def t_v114():
    """v11.4 — findings of the audit of v11.3.0 (H1, M1, M2, L1–L3): each reproduction case is a test."""
    sys.path.insert(0, SCRIPTS)
    import kitlib
    office = lambda root: sorted(os.listdir(os.path.join(root, ".book-state", "extracted-office")))  # noqa: E731

    # ---- H1: a changed .pptx / .docx keeps the path of the file its analyst opens
    root = project("h1")
    deck_rel = "sources/ch4/4.7 deck.pptx"
    deck = os.path.join(root, *deck_rel.split("/"))
    tiny_pptx(deck, ["first slide", "second slide", "third slide"])
    run("extract_office.py", "--all", root=root)
    slide_extraction(root, "ch4/4.7-deck.pptx.md", deck_rel, [1, 2, 3])
    sync(root, "--stamp")
    old_cache = office(root)
    tiny_pptx(deck, ["first slide", "second slide — corrected", "third slide"])
    run("extract_office.py", "--all", root=root)
    item = next(x for x in scan(root)["extract"] if x["path"] == deck_rel)
    target = os.path.join(root, *item["read"].split("/")) if isinstance(item.get("read"), str) else ""
    check("H1: a changed .pptx comes with the file to open AND the slides to read — two keys, never one",
          item["reason"] == "changed" and os.path.isfile(target) and kitlib.file_sha256(deck) in read(target)[:300]
          and item["read_ranges"] == ["s.2"] and item["keep"] == [{"unit": 1, "at": "s.1"}, {"unit": 3, "at": "s.3"}], item)
    slide_extraction(root, "ch4/4.7-deck.pptx.md", deck_rel, [1, 2, 3])
    rc, y = sync(root, "--stamp")
    check("H1: once the new version is stamped, the pre-extracted copy of the old version is gone (one source, one copy)",
          y.get("removedOfficeCache") == old_cache and len(office(root)) == 1 and office(root) != old_cache, (y.get("removedOfficeCache"), office(root)))

    notes_rel = "sources/ch4/4.6 notes.docx"
    notes = os.path.join(root, *notes_rel.split("/"))
    para = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"  # noqa: E731
    tiny_docx(notes, para("alpha paragraph") + para("beta paragraph") + para("gamma paragraph"))
    run("extract_office.py", "--all", root=root)
    sha = kitlib.file_sha256(notes)
    copy = read(kitlib.office_cache_path(root, sha)).split("\n")
    at = {w: next(i for i, line in enumerate(copy, 1) if w in line) for w in ("alpha", "beta", "gamma")}
    header = sorted(kitlib.kit_header_lines(copy))
    line_extraction(root, "ch4/4.6-notes.docx.md", notes_rel, [f"l.1-{at['alpha']}", f"l.{at['beta']}", f"l.{at['gamma']}"])
    sync(root, "--stamp")
    tiny_docx(notes, para("alpha paragraph") + para("beta paragraph") + para("gamma paragraph — corrected"))
    run("extract_office.py", "--all", root=root)
    item = next(x for x in scan(root)["extract"] if x["path"] == notes_rel)
    check("H1: a changed .docx too — the path of its pre-extracted copy is not overwritten by the line ranges",
          isinstance(item.get("read"), str) and item["read"].endswith(kitlib.file_sha256(notes)[:12] + ".md")
          and item["read_ranges"] == [f"l.{at['gamma']}"], item)
    check("L1: the kit's own header lines are not content — a unit that starts at line 1 is kept, and no header line is on the read list",
          header and header[0] == 1 and item["keep"] == [{"unit": 1, "at": f"l.1-{at['alpha']}"}, {"unit": 2, "at": f"l.{at['beta']}"}]
          and not any(f"l.{h}" in item["read_ranges"] for h in header), (header, item))

    long_rel = "sources/ch4/4.5 long.md"
    long_src = os.path.join(root, *long_rel.split("/"))
    write(long_src, "# Long\n\n" + "word " * 700 + "\n\nshort line b\n\nshort line c\n")
    run("extract_office.py", "--all", root=root)
    item = next(x for x in scan(root)["extract"] if x["path"] == long_rel)
    wrapped = read(os.path.join(root, *item["read"].split("/"))).split("\n")
    b, c = (next(i for i, line in enumerate(wrapped, 1) if line == w) for w in ("short line b", "short line c"))
    line_extraction(root, "ch4/4.5-long.md", long_rel, [f"l.2-{b - 2}", f"l.{b}", f"l.{c}"])
    sync(root, "--stamp")
    write(long_src, "# Long\n\n" + "word " * 700 + "\n\nshort line b\n\nshort line c — corrected\n")
    run("extract_office.py", "--all", root=root)
    item = next(x for x in scan(root)["extract"] if x["path"] == long_rel)
    check("H1: a text source that is read through a wrapped copy keeps that path when it changes",
          isinstance(item.get("read"), str) and item["read"].startswith(".book-state/extracted-office/")
          and item["read_ranges"] == [f"l.{c}"] and [k["unit"] for k in item["keep"]] == [1, 2], item)
    analyst = read(os.path.join(SKILL, "references", "source-analyst.md"))
    check("H1: the analyst prompt names both keys and never uses `read` for ranges",
          "`read_ranges`" in analyst and "ranges listed in `read`" not in analyst and "possibly `keep` and `read` " not in analyst)

    # ---- M1: the plan follows a re-extraction mechanically
    ext = "ch2/2.2-dispersion.md"
    src = "sources/ch2/2.2 dispersion.md"
    root = project("m1")
    build(root)
    sync(root, "--plan")
    write(os.path.join(root, *src.split("/")), read(os.path.join(root, *src.split("/"))) + "- a new point at the top\n")
    reextract(root, ext, ["inserted at the top", 1, 2, 3, 4, "point 5 corrected", 6, 7, 8, 9, 10])
    before = read(plan_path(root))
    rc, y = sync(root, "--stamp")
    r = (y.get("reextracted") or [{}])[0]
    check("M1: the stamp re-points the plan itself — moved units and a unit replaced in place keep their sections",
          rc == 0 and r.get("plan") == "re-pointed" and r["moved"] == ["U1-U4 -> U2-U5", "U6-U10 -> U7-U11"]
          and r["replaced"] == ["U5 -> U6 (section 2.2.1)"] and r["new"] == [1] and r["gone"] == []
          and covers(root, "2.2") == [f"ext:{ext}#U2-U3"] and covers(root, "2.2.1") == [f"ext:{ext}#U4-U7"]
          and covers(root, "2.2.2") == [f"ext:{ext}#U8-U10"] and covers(root, "2.2.2.1") == [f"ext:{ext}#U11"]
          and read(plan_path(root)) != before, (r, covers(root, "2.2"), covers(root, "2.2.1")))
    after = read(plan_path(root))
    rc, y = sync(root, "--stamp")
    check("M1: a second stamp shifts nothing again", rc == 0 and "reextracted" not in y and read(plan_path(root)) == after, y.get("reextracted"))
    rc, y = sync(root, "--plan")
    gap = [p["detail"] for p in y["problems"] if p["code"] == "coverage.gap"]
    check("M1: what is left for the architect is a blocking gap that names the new unit — and only the really changed section is stale",
          rc == 1 and codes(y) == ["coverage.gap"] and 'U1 "inserted at the top" is new' in gap[0] and "extracted again" in gap[0]
          and y["write"]["2"]["changed"] == ["2.2.1"] and os.path.isfile(os.path.join(root, ".book-state", "plan", "reextracted.json")),
          (codes(y), gap, y.get("write")))
    plan = load_plan(root)
    section(plan, "2.2")["covers"] = [f"ext:{ext}#U1-U3"]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    sl = json.loads(read(os.path.join(root, ".book-state", "plan", "slices", "ch-2.json")))
    check("M1: once the plan accounts for the new unit nothing blocks, and the slices hand each section its own units "
          "(the unit replaced in place stays on record until the architect confirms it — F1 of v11.5)",
          rc == 0 and os.path.exists(os.path.join(root, ".book-state", "plan", "reextracted.json"))
          and codes(y, "warnings").count("plan.replaced_unreviewed") == 1
          and sorted(y["write"]["2"]["changed"]) == ["2.2", "2.2.1"]
          and [u["ref"].split("#")[1] for u in sl["units"]["2.2.1"]] == ["U4", "U5", "U6", "U7"]
          and any(u.get("keys") == ["quartile"] and u["ref"].endswith("#U4") for u in sl["units"]["2.2.1"]), (y.get("write"), sl["units"]["2.2.1"]))

    root = project("m1-resume")
    build(root)
    sync(root, "--plan")
    reextract(root, ext, ["inserted at the top", 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], stamped=True)   # stamped, then the run stopped
    check("M1: a run that stopped after the stamp — the scan has nothing to read or stamp, so nothing would call the architect",
          scan(root)["extract"] == [] and "stamp" not in scan(root))
    rc, y = sync(root, "--plan")
    check("M1: the plan step applies the map itself and blocks on the unplaced unit — the resume cannot pass with shifted numbers",
          rc == 1 and y["reextracted"][0]["plan"] == "re-pointed" and y["reextracted"][0]["moved"] == ["U1-U10 -> U2-U11"]
          and codes(y) == ["coverage.gap"] and covers(root, "2.2") == [f"ext:{ext}#U2-U3"] and y["write"] == {}, (y.get("reextracted"), codes(y), y.get("write")))
    rc, y = sync(root, "--plan")
    check("M1: running the plan step again repeats the gap and shifts nothing twice",
          rc == 1 and "reextracted" not in y and covers(root, "2.2") == [f"ext:{ext}#U2-U3"], y.get("reextracted"))

    ext4 = "ch4/4-normal.md"
    root = project("m1-gone")
    plan = load_plan(root)
    section(plan, "4.1")["covers"] = [f"ext:{ext4}#U1-U3"]
    section(plan, "4.2")["covers"] = [f"ext:{ext4}#U7"]
    plan["omitted"] = [{"ref": f"ext:{ext4}#U4-U6", "state": "omitted_justified", "reason": "worked examples repeated in 4.1"}]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    reextract(root, ext4, [1, 2, "a new idea between two old ones", 3, 4, 5, 6])          # old U7 is gone
    rc, y = sync(root, "--stamp")
    r = y["reextracted"][0]
    plan = load_plan(root)
    check("M1: a range is split around a new unit, an omitted range moves with its reason, a vanished unit leaves the plan",
          r["moved"] == ["U3-U6 -> U4-U7"] and r["new"] == [3] and r["gone"] == ["U7 (was in: section 4.2)"] and r["emptied"] == ["4.2"]
          and covers(root, "4.1") == [f"ext:{ext4}#U1-U2", f"ext:{ext4}#U4"] and covers(root, "4.2") == []
          and plan["omitted"] == [{"ref": f"ext:{ext4}#U5-U7", "state": "omitted_justified", "reason": "worked examples repeated in 4.1"}],
          (r, covers(root, "4.1"), plan["omitted"]))
    rc, y = sync(root, "--plan")
    gap = [p["detail"] for p in y["problems"] if p["code"] == "coverage.gap"]
    check("M1: the gap says where the new unit sits, and a section that lost every unit blocks until it is decided",
          rc == 1 and sorted(codes(y)) == ["coverage.gap", "plan.section_emptied"] and 'U3 "a new idea between two old ones" is new and follows a unit of section 4.1' in gap[0], y["problems"])
    plan = load_plan(root)
    section(plan, "4.1")["covers"] = [f"ext:{ext4}#U1-U4"]
    plan["chapters"][3]["sections"] = [s for s in plan["chapters"][3]["sections"] if s["id"] != "4.2"]
    plan["removed"] = ["4.2"]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    check("M1: both answered — the plan passes and the record is closed",
          rc == 0 and not os.path.exists(os.path.join(root, ".book-state", "plan", "reextracted.json")), y["problems"])

    root = project("m1-fix")
    build(root)
    sync(root, "--plan")
    before = read(plan_path(root))
    edit(extraction(root, ext), "- teaches: point 7", "- teaches: point 7 with the condition n > 1")
    kitlib.update_frontmatter(extraction(root, ext), {"read_id": kitlib.parse_extraction(extraction(root, ext))["sha256"]}, remove=("sha256",))
    rc, y = sync(root, "--stamp")
    r = (y.get("reextracted") or [{}])[0]
    rc2, y2 = sync(root, "--plan")
    check("M1: an extraction corrected in place (audit fix, same source) keeps every number — reported, nothing re-pointed, one section stale",
          rc == 0 and r.get("replaced") == ["U7 -> U7 (section 2.2.2)"] and r["moved"] == [] and r["new"] == [] and r["plan"] == "no reference had to change"
          and read(plan_path(root)) == before and rc2 == 0 and y2["write"]["2"]["changed"] == ["2.2.2"], (r, y2.get("write")))
    arch = read(os.path.join(SKILL, "references", "book-architect.md"))
    check("M1: the architect is told that unit numbers are not its job",
          "never shift unit numbers yourself" in arch and "re-map `covers`" not in arch and "`replaced`" in arch and "plan.section_emptied" in arch)

    root = project("batch")
    build(root)
    audit_with_finding(root)
    args = ("--set-audit", "approved")
    check("approval: report stays pending without a later confirmation",
          scan(root)["audit"]["approval"]["reference"] == "A1-B1"
          and codes(sync(root, *args)[1]) == ["audit.gate"])
    check("approval: no recheck can close a pending finding", codes(recheck(root, 1, "fixed")[1]) == ["audit.gate"])
    os.remove(os.path.join(root, ".book-state/audits/audit-1.part-recheck.json"))
    check("approval: wrong report or scope refused",
          codes(sync(root, *args, "--confirm", "A2-B1")[1]) == ["audit.gate"]
          and codes(sync(root, *args, "--confirm", "A1-B1", "--findings", "F7")[1]) == ["audit.scope"])
    set_config(root, raw={"audit": {"max_fix_batches": 2}})
    user_decision(root, "แก้ A1-B1 F1")
    rc, y = sync(root, *args, "--confirm", "A1-B1", "--findings", "F1")
    check("approval: one scoped batch", rc == 0 and y["audit"]["scope"] == ["F1"]
          and codes(sync(root, *args, "--confirm", "A1-B1")[1]) == ["audit.gate"], y)
    rc, y = recheck(root, 1, "still_open")
    check("approval: a recheck consumes the batch and rotates its reference", rc == 0
          and y["audit"]["reference"] == "A1-B2" and codes(sync(root, *args, "--confirm", "A1-B1")[1]) == ["audit.gate"], y)
    user_decision(root, "apply-fixes A1-B2 all")
    sync(root, *args, "--confirm", "A1-B2")
    recheck(root, 1, "still_open")
    check("approval: enforce the batch cap", codes(sync(root, *args, "--confirm", "A1-B3")[1]) == ["audit.batches"])
    check("approval: no combined merge and approval", sync(root, "--merge-audit", *args)[0] == 2)


    root = project("stale-approval")
    build(root)
    audit_with_finding(root)
    touch_draft(root, "2")
    check("approval: a changed draft invalidates an old report", codes(sync(root, *args, "--confirm", "A1-B1")[1]) == ["audit.stale"])
    check("approval: an existing report cannot be overwritten", codes(audit_with_finding(root)[1]) == ["audit.exists"])

    # ---- L2: --rewrite is decided by script
    root = project("l2-rewrite")
    build(root)
    rc, y = sync(root, "--plan")
    rc2, y2 = sync(root, "--plan", "--rewrite")
    sl = json.loads(read(os.path.join(root, ".book-state", "plan", "slices", "ch-3.json")))
    check("L2: sync_state.py --plan --rewrite lists every chapter in full and the slices say so",
          y["write"] == {} and rc2 == 0 and y2.get("rewrite") is True and sorted(y2["write"]) == ["1", "2", "3", "4"]
          and all(w["mode"] == "full" and "--rewrite" in w["reason"] for w in y2["write"].values()) and y2["current"] == []
          and sl["write"]["mode"] == "full", (y.get("write"), y2.get("write"), sl["write"]))
    touch_draft(root, "3")
    build(root)
    rc, y = sync(root, "--plan")
    check("L2: the request holds until every chapter was written again (F7 of v11.5) — the written one is current, the others are still listed",
          rc == 0 and sorted(y["write"]) == ["1", "2", "4"] and y["current"] == ["3"]
          and all(w["mode"] == "full" and "--rewrite" in w["reason"] for w in y["write"].values()), (y.get("write"), y.get("current")))


def t_v115():
    """v11.5 — findings of the audit of v11.4.0 (F1–F7 and two smaller points): each reproduction case is a test."""
    sys.path.insert(0, SCRIPTS)
    import kitlib
    record = lambda root: os.path.join(root, ".book-state", "plan", "reextracted.json")  # noqa: E731
    ext = "ch2/2.2-dispersion.md"
    src = "sources/ch2/2.2 dispersion.md"

    # ---- F1: a unit replaced in place stays on record until the architect confirms its place
    root = project("f1")
    build(root)
    sync(root, "--plan")
    write(os.path.join(root, *src.split("/")), read(os.path.join(root, *src.split("/"))) + "- point 5 was corrected\n")
    reextract(root, ext, [1, 2, 3, 4, "point 5 corrected", 6, 7, 8, 9, 10])
    rc, y = sync(root, "--stamp")
    r = (y.get("reextracted") or [{}])[0]
    check("F1: the stamp reports the replaced unit and says how the architect confirms it",
          rc == 0 and r.get("replaced") == ["U5 -> U5 (section 2.2.1)"] and "reextracted_reviewed" in r.get("architect", "")
          and os.path.isfile(record(root)), r)
    rc, y = sync(root, "--stamp")                                        # the run stopped here; a new session begins
    s = scan(root)
    check("F1: after an interruption the scan still says that the architect is due — nothing else would call it",
          "reextracted" not in y and s["extract"] == [] and "stamp" not in s
          and s.get("replan", {}).get("extractions") == [{"extraction": ext, "replaced": ["U5 -> U5 (section 2.2.1)"]}], s.get("replan"))
    rc, y = sync(root, "--plan")
    again = (y.get("reextracted") or [{}])[0]
    check("F1: the plan step does not block, but repeats the entry and warns until it is confirmed",
          rc == 0 and again.get("pending") is True and again.get("replaced") == ["U5 -> U5 (section 2.2.1)"]
          and codes(y, "warnings").count("plan.replaced_unreviewed") == 1 and os.path.isfile(record(root))
          and y["write"]["2"]["changed"] == ["2.2.1"], (again, codes(y, "warnings"), y.get("write")))
    touch_draft(root, "2")
    build(root)
    rc, v = validate(root)
    check("F1: the validator puts the unconfirmed unit before the auditor (a warning, not a block)",
          rc == 0 and "plan.replaced_unreviewed" in codes(v, "warnings"), (codes(v), codes(v, "warnings")))
    plan = load_plan(root)
    plan["reextracted_reviewed"] = [ext]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    check("F1: the architect's confirmation closes the record, and the script takes the key out of the plan again",
          rc == 0 and y.get("reviewed") == [ext] and "reextracted" not in y and "plan.replaced_unreviewed" not in codes(y, "warnings")
          and not os.path.exists(record(root)) and "reextracted_reviewed" not in load_plan(root) and "replan" not in scan(root), y)

    root = project("f1-moved")
    build(root)
    sync(root, "--plan")
    write(os.path.join(root, *src.split("/")), read(os.path.join(root, *src.split("/"))) + "- point 5 is another topic now\n")
    reextract(root, ext, [1, 2, 3, 4, "a topic that belongs to 2.2.2", 6, 7, 8, 9, 10])
    sync(root, "--stamp")
    plan = load_plan(root)
    section(plan, "2.2.1")["covers"] = [f"ext:{ext}#U3-U4", f"ext:{ext}#U6"]
    section(plan, "2.2.2")["covers"] = [f"ext:{ext}#U5", f"ext:{ext}#U7-U9"]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    check("F1: moving the replaced unit to another section is an answer too — no confirmation key needed",
          rc == 0 and "plan.replaced_unreviewed" not in codes(y, "warnings") and not os.path.exists(record(root)), (y["problems"], codes(y, "warnings")))

    root = project("f1-fix")
    build(root)
    sync(root, "--plan")
    edit(extraction(root, ext), "- teaches: point 7", "- teaches: point 7 with the condition n > 1")
    kitlib.update_frontmatter(extraction(root, ext), {"read_id": kitlib.parse_extraction(extraction(root, ext))["sha256"]}, remove=("sha256",))
    rc, y = sync(root, "--stamp")
    rc2, y2 = sync(root, "--plan")
    check("F1: an extraction corrected in place for the same source version (an audit fix) needs no review — the source did not move",
          rc == 0 and rc2 == 0 and "reextracted_reviewed" not in y["reextracted"][0]["architect"]
          and "plan.replaced_unreviewed" not in codes(y2, "warnings") and "replan" not in scan(root) and not os.path.exists(record(root)),
          (y.get("reextracted"), codes(y2, "warnings")))

    # ---- F2: an invalid content.level stops the plan step before anything is listed for a writer
    root = project("f2")
    shutil.rmtree(os.path.join(root, ".book-state", "drafts"))
    set_config(root, level=3)
    rc, y = sync(root, "--plan")
    check("F2: sync_state.py --plan blocks on an invalid content.level instead of listing the book for level 2",
          rc == 1 and codes(y) == ["config.level"] and "write" not in y
          and not os.path.isdir(os.path.join(root, ".book-state", "plan", "slices")), y)
    set_config(root, level=1)
    rc, y = sync(root, "--plan")
    check("F2: with a valid level the same call lists the chapters at that level", rc == 0 and y["level"] == 1 and sorted(y["write"]) == ["1", "2", "3", "4"], y)

    # ---- F3: what is left to read after a change is given as ranges, not line by line
    root = project("f3")
    rel = "sources/ch4/4.8 lines.md"
    path = os.path.join(root, *rel.split("/"))
    body = ["# Title", "", "alpha one", "", "alpha two", "", "## Beta", "", "beta one", "", "beta two", "", "beta three", "", "## Gamma", "", "gamma one"]
    write(path, "\n".join(body) + "\n")
    line_extraction(root, "ch4/4.8-lines.md", rel, ["l.1-6", "l.7-14", "l.15-17"])
    sync(root, "--stamp")
    body[8], body[12] = "beta one — corrected", "beta three — corrected"
    write(path, "\n".join(body) + "\n")
    item = next(x for x in scan(root)["extract"] if x["path"] == rel)
    check("F3: a changed passage is one range that bridges its blank lines, and never reaches into a kept unit",
          item["keep"] == [{"unit": 1, "at": "l.1-6"}, {"unit": 3, "at": "l.15-17"}] and item["read_ranges"] == ["l.7-13"], item)
    check("F3: ranges do not join across a line that belongs to a kept unit",
          kitlib._all_ranges([5, 7, 11], bridge=lambda i: i != 9) == ["5-7", "11"] and kitlib._all_ranges([5, 7, 9]) == ["5", "7", "9"])

    # ---- F4: no file carries a version label of its own that can be left behind
    stale = []
    for base, _, names in os.walk(PLUGIN):
        for name in names:
            if name.endswith((".py", ".js", ".css", ".html")) or (name == "SKILL.md") or base.endswith("agents"):
                head = "\n".join(read(os.path.join(base, name)).split("\n")[:12])
                for m in re.finditer(r"\bv(\d+\.\d+)\b", head):
                    if not kitlib.KIT_VERSION.startswith(m.group(1) + "."):
                        stale.append(f"{name}: v{m.group(1)}")
    check("F4: headers of scripts, templates, skills and agents name no other kit version than the current one", not stale, stale)

    # ---- F5: an extraction that stopped before its source did is offered again — not planned around
    root = project("f5")
    pdf = "sources/ch4/4.3 long.pdf"
    tiny_pdf(os.path.join(root, *pdf.split("/")), 25)
    if kitlib.pdf_page_count(os.path.join(root, *pdf.split("/"))) is None:
        print("SKIP  F5 PDF checks (the page count of the test PDF cannot be read)")
    else:
        def pdf_units(last):
            lines = ["---", f"source: {pdf}", 'chapter: "4"', "---", "", "# Units", ""]
            for n in range(1, last + 1):
                lines += [f"## U{n} [p.{n}] (important) page {n}", f"- teaches: page {n}", ""]
            write(extraction(root, "ch4/4.3-long.pdf.md"), "\n".join(lines) + "# Key verbatim\n\nnone\n")
        pdf_units(20)
        rc, y = sync(root, "--stamp")
        item = next((x for x in scan(root)["extract"] if x["path"] == pdf), None)
        check("F5: stamped but truncated — the next scan hands the source to its analyst again, with the place to resume",
              rc == 1 and "extraction.truncated" in codes(y) and item is not None and item["reason"] == "truncated"
              and item["resume_after"] == "p.20" and item["previous_units"] == 20 and item["pages"] == 25, item)
        pdf_units(25)                                               # the analyst read on (and dropped the sha256 line)
        rc, y = sync(root, "--stamp")
        check("F5: once the units reach the last page the source is no longer listed",
              "extraction.truncated" not in codes(y) and not [x for x in scan(root)["extract"] if x["path"] == pdf], codes(y))
    analyst = read(os.path.join(SKILL, "references", "source-analyst.md"))
    check("F5: the analyst prompt says what to do with a truncated entry", "`reason: truncated`" in analyst and "`resume_after`" in analyst)

    # ---- F6: a draft carries content only — no code, no styles, no colours of its own
    root = project("f6")
    build(root)
    base = read(draft(root, "2"))
    marker = '<div class="callout summary">'
    assert marker in base
    write(draft(root, "2"), base.replace(marker, '<script>alert(1)</script><p onclick="x()">a</p>' + marker, 1))
    build(root)
    rc, v = validate(root)
    detail = next((p["detail"] for p in v["problems"] if p["code"] == "draft.foreign_markup"), "")
    check("F6: a <script> or an event attribute in a draft blocks validation", rc == 1 and "<script>" in detail and "onclick= attribute" in detail, v["problems"])
    write(draft(root, "2"), base.replace(marker, '<figure id="fig-2-9-z"><svg viewBox="0 0 64 30" role="img" aria-label="x">'
                                         '<rect width="10" height="5" fill="#000000"/><text x="1" y="9" fill="black">a</text>'
                                         '<path d="M0 0L5 5" stroke="var(--fig-1)" fill="none"/></svg><figcaption>c</figcaption></figure>'
                                         '<p style="color: #ffffff; margin: 0">b</p>' + marker, 1))
    build(root)
    rc, v = validate(root)
    detail = next((w["detail"] for w in v["warnings"] if w["code"] == "draft.hard_colour"), "")
    check("F6: colours written as literals are put before the writer and the auditor — CSS variables, none and currentColor are not",
          rc == 0 and "3 colour(s)" in detail and 'fill="#000000"' in detail and 'fill="black"' in detail and "style color: #ffffff" in detail, v["warnings"])
    write(draft(root, "2"), base)
    build(root)
    rc, v = validate(root)
    clean = True
    for level in (1, 2):
        for name in sorted(os.listdir(os.path.join(HERE, "fixtures", "drafts", f"L{level}"))):
            m = kitlib.draft_markup_issues(read(os.path.join(HERE, "fixtures", "drafts", f"L{level}", name)))
            clean = clean and not m["foreign"] and not m["colours"]
    check("F6: the sample book itself has neither (both levels), and prose or code samples about colours are not attributes",
          rc == 0 and clean and "draft.hard_colour" not in codes(v, "warnings")
          and kitlib.draft_markup_issues('<p>red, #fff</p><pre><code>&lt;rect fill="#000"/&gt; fill="#000"</code></pre><!-- <script> -->') == {"foreign": [], "colours": []})


    # ---- F7: a rewrite that was asked for is owed until it happened
    root = project("f7")
    build(root)
    sync(root, "--plan")
    sync(root, "--plan", "--rewrite")
    build(root)                                                     # no writer ran (interrupted, or they failed)
    rc, v = validate(root)
    rc2, y = sync(root, "--plan")                                   # the next run, without the flag
    check("F7: a rewrite nobody carried out blocks validation and is listed again by a plain plan step and by the scan",
          rc == 1 and codes(v).count("draft.stale") == 4 and sorted(y["write"]) == ["1", "2", "3", "4"]
          and scan(root)["level"]["write_full"] == ["1", "2", "3", "4"], (codes(v), y.get("write")))
    for cid in "1234":
        touch_draft(root, cid)
    build(root)
    rc, v = validate(root)
    rc2, y = sync(root, "--plan")
    check("F7: once every chapter was written again the request is spent", rc == 0 and y["write"] == {} and y["current"] == ["1", "2", "3", "4"], (codes(v), y.get("write")))

    # ---- smaller points: facts the merge establishes are not doubled; a supplement is marked once
    root = project("merge-dup")
    build(root)
    adir = os.path.join(root, ".book-state", "audits")
    ok_part = lambda n, c: write(os.path.join(adir, f"audit-{n}.part-ch-{c}.json"), json.dumps({"mode": "chapter", "chapter": c, "level": 2, "findings": []}))  # noqa: E731
    write(draft(root, "2"), read(draft(root, "2")) + "<!-- edited before scan -->\n")
    ok_part(1, "1")
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "1", "2")
    first = y["audit"]["findings"]
    ok_part(2, "1")
    ok_part(2, "2")
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "1", "2")
    second = y["audit"]["findings"]
    check("merge: a part that reported this time closes 'did not report'; a draft that still differs is raised once, not carried on top",
          len(first) == 2 and len(second) == 1 and "changed after its page was built" in second[0] and "carried" not in second[0]
          and len(y["audit"]["closed_prior"]) == 1, (first, second, y["audit"].get("closed_prior")))
    root = project("supp-twice")
    build(root)
    text = read(draft(root, "2"))
    m = re.search(r'data-supplement="([^"]+)"', text)
    write(draft(root, "2"), text.replace(marker, f'<div data-supplement="{m.group(1)}"><p>again</p></div>' + marker, 1))
    build(root)
    rc, v = validate(root)
    check("supplement: the same planned supplement marked twice is reported",
          any(w["code"] == "supplement.misplaced" and "2 times" in w["detail"] for w in v["warnings"]), v["warnings"])


def t_static_contract():
    """Hooks shared by templates, stylesheet, script and build — cheap guards against drift."""
    css = read(os.path.join(TEMPLATES, "assets", "style.css"))
    js = read(os.path.join(TEMPLATES, "assets", "app.js"))
    shells = read(os.path.join(TEMPLATES, "chapter-shell.html")) + read(os.path.join(TEMPLATES, "book-shell.html"))
    for hook in ('id="toc-open"', 'id="theme-toggle"', 'id="progress"', 'id="appearance-open"', 'id="main"',
                 'name="book-kit:template" content="11"', "assets/theme.css", "assets/book-data.js"):
        check(f"shells carry {hook}", shells.count(hook) == 2, shells.count(hook))
    check("stylesheet: no hard-coded text/background colours outside tokens",
          not re.search(r"(?<![-\w])(?:color|background(?:-color)?)\s*:\s*#[0-9a-fA-F]{3,8}", css))
    check("stylesheet: focus-visible, reduced-motion and print rules present",
          ":focus-visible" in css and "prefers-reduced-motion" in css and "@media print" in css)
    check("stylesheet: no hover state changes a solved colour pair; where-lines and muted highlights are styled",
          "brightness(" not in css and ".where" in css and "figcaption strong" in css)
    check("script: reading progress follows renumbered ids", "idHistory" in js and "idEpoch" in js)
    for cls in ("toc-ch", "toc-count", "twisty", "book-progress", "agenda-bar", "agenda-progress", "table-wrap", "copy-btn", "swatch"):
        check(f"class .{cls} is known to both stylesheet and script/build", cls in css and (cls in js or cls in read(os.path.join(SCRIPTS, "build_book.py"))))
    fonts = set(re.findall(r"url\(fonts/([\w.-]+)\)", css))
    check("fonts: every @font-face file is bundled (with its licence)", fonts and all(
        os.path.isfile(os.path.join(TEMPLATES, "assets", "fonts", f)) for f in fonts)
        and os.path.isfile(os.path.join(TEMPLATES, "assets", "fonts", "LICENSE.txt")), fonts)
    from pathlib import Path
    import tomllib
    sys.path.insert(0, SCRIPTS)
    home = Path(PLUGIN)
    entry = json.loads((Path(REPO) / ".agents/plugins/marketplace.json").read_text("utf8"))["plugins"][0]
    manifest = json.loads((home / ".codex-plugin/plugin.json").read_text("utf8"))
    import kitlib
    check("Codex: local marketplace -> manifest -> skill", (Path(REPO) / entry["source"]["path"]).resolve() == home
          and manifest["name"] == entry["name"] == "book-kit" and manifest["version"] == kitlib.KIT_VERSION == "2.1.2"
          and (home / manifest["skills"] / "book-kit/SKILL.md").is_file())
    skill = Path(SKILL)
    prompts = [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]
    roles = [tomllib.loads(p.read_text("utf8")) for p in (skill / "scaffold/.codex/agents").glob("*.toml")]
    check("Codex: five distinct roles with resolvable instructions", len({r["name"] for r in roles}) == 5
          and all(r["description"] and r["developer_instructions"] and
                  (skill / "references" / (r["name"].replace("_", "-") + ".md")).is_file() for r in roles))
    allp = "\n".join(p.read_text("utf8") for p in prompts)
    scripts = set(re.findall(r"\b(\w+_\w+\.py)\b", allp))
    check("Codex: prompt scripts are bundled", scripts and all(os.path.isfile(os.path.join(SCRIPTS, name)) for name in scripts), scripts)
    check("Codex: obsolete plugin commands are gone", not re.search(r"CLAUDE_PLUGIN_ROOT|/book-kit:|UserPromptExpansion", allp))


def t_v116():
    """v11.6 — findings of the audit of v11.5.0 (F1–F4, F6): each reproduction case is a test."""
    def drop_chapter(root, cid):
        plan = load_plan(root)
        gone = [s["id"] for ch in plan["chapters"] if ch["id"] == cid for s in ch["sections"]]
        plan["chapters"] = [ch for ch in plan["chapters"] if ch["id"] != cid]
        plan["removed"] = gone
        save_plan(root, plan)

    def new_extraction(root, rel, src, chapter, units):
        lines = ["---", f"source: {src}", f'chapter: "{chapter}"', "---", "", "# Overview", "", "New.", "", "# Units", ""]
        for n, title in enumerate(units, 1):
            lines += [f"## U{n} [l.{n + 2}] (important) {title}", f"- teaches: {title}", "- visual: none", ""]
        write(extraction(root, rel), "\n".join(lines + ["# Key verbatim", "", "none", ""]))

    # ---- F1: a chapter number that is used again never inherits its predecessor's draft
    root = project("v116-f1")
    build(root)
    run("scan_sources.py", "--commit", root=root)
    old_text = read(draft(root, "4"))
    shutil.rmtree(os.path.join(root, "sources", "ch4"))
    sync(root, "--sources")
    drop_chapter(root, "4")
    rc, y = sync(root, "--plan")
    retired = os.path.join(root, ".book-state", "drafts", "removed", "L2", "ch-4.html")
    check("F1: the draft of a chapter that left the plan is moved out of the store (kept under drafts/removed/)",
          y.get("status") == "OK" and not os.path.exists(draft(root, "4")) and os.path.isfile(retired)
          and read(retired) == old_text and y.get("drafts_retired") == ["L2/ch-4.html -> removed/L2/ch-4.html"], y)
    build(root)
    rc, v = validate(root)
    check("F1: the book without the chapter validates", rc == 0 and not os.path.exists(page(root, "ch-4.html")), v.get("problems"))
    # the pre-v11.6 state: the predecessor's draft is still lying in the store
    shutil.copyfile(retired, draft(root, "4"))
    write(os.path.join(root, "sources", "ch4", "4 regression.md"), "# regression\n\n- line\n- residual\n")
    new_extraction(root, "ch4/4-regression.md", "sources/ch4/4 regression.md", "4", ["regression", "residual"])
    sync(root, "--stamp")
    plan = load_plan(root)
    plan.pop("removed", None)
    plan["chapters"].append({"id": "4", "title_th": "การถดถอย", "page": "ch-4.html", "sections": [
        {"id": "4.1", "title_th": "พื้นฐาน", "priority": "important", "learning_goals": ["concept"], "covers": ["ext:ch4/4-regression.md#U1"]},
        {"id": "4.2", "title_th": "ส่วนเหลือ", "priority": "important", "learning_goals": ["concept"], "covers": ["ext:ch4/4-regression.md#U2"]}]})
    save_plan(root, plan)
    s = scan(root)
    rc, y = sync(root, "--plan")
    check("F1: a draft nothing is on record for is not current — the new chapter 4 is listed in mode full",
          y.get("write", {}).get("4", {}).get("mode") == "full" and "not written for this chapter" in y["write"]["4"].get("reason", "")
          and "4" not in y.get("current", []) and "4" in s["level"]["write_full"], (y.get("write"), y.get("current"), s["level"]))
    rc, v = rejected_candidate(root)
    check("F1: … and until it is written, validation blocks (draft.stale) instead of passing on the old text",
          rc == 1 and "draft.stale" in codes(v) and any("nothing is on record" in p["detail"] for p in v["problems"]), v.get("problems"))
    rc, y = sync(root, "--plan")
    check("F1: … and the next plan step lists it again (the briefing alone does not make it current)",
          y.get("write", {}).get("4", {}).get("mode") == "full", y.get("write"))
    write(draft(root, "4"), '<!-- book-kit:draft chapter="4" level="2" rev="1" -->\n<p class="lead">การถดถอยอธิบายความสัมพันธ์ของสองตัวแปร</p>\n'
          '<h2 id="sec-4-1">4.1 พื้นฐาน</h2>\n<p>เส้นถดถอย (regression) คือเส้นตรงที่อธิบายข้อมูลได้ดีที่สุด ใช้ทำนายค่าของตัวแปรหนึ่งจากอีกตัวแปรหนึ่ง</p>\n'
          '<h2 id="sec-4-2">4.2 ส่วนเหลือ</h2>\n<p>ส่วนเหลือ (residual) คือผลต่างระหว่างค่าจริงกับค่าที่เส้นถดถอยทำนาย ยิ่งเล็กเส้นยิ่งอธิบายข้อมูลได้ดี</p>\n'
          '<div class="callout summary"><ul><li>เส้นถดถอยสรุปความสัมพันธ์</li><li>ส่วนเหลือวัดความคลาดเคลื่อน</li><li>ใช้ทำนายค่า</li></ul></div>\n')
    build(root)
    rc, v = validate(root)
    rc2, y = sync(root, "--plan")
    check("F1: once written from the briefing the chapter validates and is current", rc == 0 and y.get("write") == {}
          and "4" in y.get("current", []), (v.get("problems"), y.get("write")))
    fresh = project("v116-f1-legacy")
    os.remove(os.path.join(fresh, ".book-state", "drafts", "L2", "inputs.json")) if os.path.exists(
        os.path.join(fresh, ".book-state", "drafts", "L2", "inputs.json")) else None
    rc, y = sync(fresh, "--plan")
    check("F1: drafts from before the ledger (no inputs.json yet) are still adopted, not rewritten",
          y.get("write") == {} and len(y.get("current", [])) == 4, y.get("write"))

    # ---- F2: a renumbering puts chapters and sections where their new number belongs
    root = project("v116-f2")
    build(root)
    run("scan_sources.py", "--commit", root=root)
    src = os.path.join(root, "sources")
    os.rename(os.path.join(src, "ch3"), os.path.join(src, "chX"))
    os.rename(os.path.join(src, "ch4"), os.path.join(src, "ch3"))
    os.rename(os.path.join(src, "chX"), os.path.join(src, "ch4"))
    os.rename(os.path.join(src, "ch3", "4 normal.md"), os.path.join(src, "ch3", "3 normal.md"))
    os.rename(os.path.join(src, "ch4", "3 probability.md"), os.path.join(src, "ch4", "4 probability.md"))
    rc, y = sync(root, "--sources")
    plan = load_plan(root)
    check("F2: swapping two source chapters renumbers the book and keeps its chapters in number order",
          y.get("renumbered") == [{"3": "4", "4": "3"}] and [ch["id"] for ch in plan["chapters"]] == ["1", "2", "3", "4"]
          and plan["chapters"][2]["title_th"] == "การแจกแจงปกติ", [ch["id"] for ch in plan["chapters"]])
    rc, y = sync(root, "--plan")
    rcb, b = build(root)
    rc, v = validate(root)
    check("F2: … nothing is rewritten, the pages follow in number order and the book validates",
          y.get("write") == {} and b.get("pages") == ["index.html", "ch-1.html", "ch-2.html", "ch-3.html", "ch-4.html"]
          and rc == 0 and v["warningCount"] == 0, (b.get("pages"), v.get("problems"), v.get("warnings")))
    plan = load_plan(root)
    plan["chapters"] = [plan["chapters"][i] for i in (0, 1, 3, 2)]
    save_plan(root, plan)
    rc, v = validate(root)
    check("F2: chapters out of number order in the plan are put before the auditor (plan.order)",
          "plan.order" in codes(v, "warnings") and any("chapter 3 comes after chapter 4" in w["detail"] for w in v["warnings"]), v.get("warnings"))
    rc, y = sync(root, "--plan")
    check("F2: … and the plan step sorts them (chapter numbers follow the source folders)",
          y.get("chapters_sorted") == ["1", "2", "3", "4"] and [ch["id"] for ch in load_plan(root)["chapters"]] == ["1", "2", "3", "4"], y.get("chapters_sorted"))
    root = project("v116-f2-sections")
    build(root)
    plan = load_plan(root)
    section(plan, "3.3")["covers"] = ["ext:ch3/3-probability.md#U9-U11"]
    plan["chapters"][2]["sections"].append({"id": "3.4", "title_th": "หัวข้อใหม่", "priority": "important", "learning_goals": ["concept"],
                                            "covers": ["ext:ch3/3-probability.md#U12"]})
    plan["renumber_request"] = ["3.4=3.2", "3.2=3.3", "3.3=3.4"]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    plan = load_plan(root)
    ids = [s["id"] for s in plan["chapters"][2]["sections"]]
    check("F2: a section the architect asks to have between two others moves there (the new 3.2 follows 3.1)",
          ids == ["3.1", "3.2", "3.3", "3.4"] and plan["chapters"][2]["sections"][1]["title_th"] == "หัวข้อใหม่"
          and "plan.order" not in codes(y, "warnings"), (ids, y.get("warnings")))
    w = y.get("write", {}).get("3", {})
    check("F2: … the writer adds the new section and rewrites the one that lost a unit; the others keep their text",
          w.get("mode") == "delta" and w.get("added") == ["3.2"] and w.get("changed") == ["3.4"] and not w.get("reordered")
          and '<h2 id="sec-3-3">3.3 กฎการบวกและกฎการคูณ' in read(draft(root, "3")), w)

    # ---- F6: delete a middle chapter and shift the later ones, in one step
    root = project("v116-f6")
    build(root)
    run("scan_sources.py", "--commit", root=root)
    src = os.path.join(root, "sources")
    shutil.rmtree(os.path.join(src, "ch2"))
    os.rename(os.path.join(src, "ch3"), os.path.join(src, "ch2"))
    os.rename(os.path.join(src, "ch2", "3 probability.md"), os.path.join(src, "ch2", "2 probability.md"))
    os.rename(os.path.join(src, "ch4"), os.path.join(src, "ch3"))
    os.rename(os.path.join(src, "ch3", "4 normal.md"), os.path.join(src, "ch3", "3 normal.md"))
    prob_text, central_text = read(draft(root, "3")), read(draft(root, "2"))
    rc, y = sync(root, "--sources")
    check("F6: the renumbering cannot happen while chapter 2 is in the plan — said, with what happens next",
          "chapter 2 already exists" in y.get("renumber_skipped", "") and "renumbers by itself" in y["renumber_skipped"], y.get("renumber_skipped"))
    rc, y = sync(root, "--plan")
    drift = [w["detail"] for w in y.get("warnings", []) if w["code"] == "plan.chapter_drift"]
    check("F6: until then the plan step says which chapter has to leave the plan (plan.chapter_drift)",
          rc == 1 and "plan.covers_ref" in codes(y) and len(drift) == 1 and "3 -> 2, 4 -> 3" in drift[0]
          and "removes chapter 2" in drift[0], y.get("warnings"))
    drop_chapter(root, "2")                                      # the architect's answer
    rc, y = sync(root, "--plan")
    plan = load_plan(root)
    check("F6: once the chapter has left the plan the book follows the source folders by itself",
          y.get("status") == "OK" and y.get("renumbered_from_sources") == {"3": "2", "4": "3"}
          and [ch["id"] for ch in plan["chapters"]] == ["1", "2", "3"] and y.get("write") == {}
          and [s["id"] for s in plan["chapters"][1]["sections"]] == ["2.1", "2.2", "2.3"], (y.get("problems"), y.get("write")))
    moved = read(draft(root, "2"))
    check("F6: … the drafts moved with their chapters; the removed chapter's draft is kept aside, not overwritten",
          '<h2 id="sec-2-1">2.1 ' in moved and moved.split("\n", 2)[1] == prob_text.split("\n", 2)[1]
          and read(os.path.join(root, ".book-state", "drafts", "removed", "L2", "ch-2.html")) == central_text
          and y.get("drafts_retired") == ["L2/ch-2.html -> removed/L2/ch-2.html"], (moved[:160], y.get("drafts_retired")))
    check("F6: … and no draft is left for a chapter that is not in the plan", not os.path.exists(draft(root, "4")), os.listdir(os.path.dirname(draft(root, "4"))))
    build(root)
    rc, v = validate(root)
    fm = read(extraction(root, "ch3/3-probability.md"))
    check("F6: the book validates as chapters 1–3 and the extractions name their new chapter",
          rc == 0 and v["warningCount"] == 0 and 'chapter: "2"' in fm and sorted(n for n in os.listdir(os.path.join(root, "book")) if n.endswith(".html")) ==
          ["ch-1.html", "ch-2.html", "ch-3.html", "index.html"], (rc, v.get("warnings"), sorted(os.listdir(os.path.join(root, "book")))))
    s = scan(root)
    check("F6: … and the next scan has nothing left to do", "state" not in s and s["extract"] == [] and s["level"]["current"] == ["1", "2", "3"], s.get("state"))

    # ---- F4: a source outside a numbered chapter folder is named
    root = project("v116-f4")
    write(os.path.join(root, "sources", "misc", "notes.md"), "# notes\n\n- one\n")
    s = scan(root)
    check("F4: the scan names sources that carry no chapter number", s.get("unnumbered", {}).get("files") == ["sources/misc/notes.md"]
          and "architect" in s["unnumbered"]["tell_user"], s.get("unnumbered"))
    check("F4: a normal project has no such entry", "unnumbered" not in scan(project("v116-f4-clean")))


# ----------------------------------------------------------------------------- browser
def t_browser(root, renumbered):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP  browser tests (Playwright is not installed)")
        return
    from pathlib import Path
    base = (Path(root) / "book").as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("BOOK_KIT_BROWSER"))
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, color_scheme="light", reduced_motion="reduce")
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.goto(base + "/ch-2.html")
        pg.wait_for_timeout(300)
        html = pg.locator("html")
        check("browser: page boots (js class, theme resolved, fonts loaded)", "js" in (html.get_attribute("class") or "")
              and html.get_attribute("data-theme") == "light"
              and pg.evaluate("document.fonts.check('600 16px \"BK Head\"', 'ก') && document.fonts.check('400 16px \"BK Text\"', 'กa')"))
        check("browser: tables are wrapped and the highlighter stroke is applied",
              pg.evaluate("document.querySelectorAll('main table').length === document.querySelectorAll('main .table-wrap > table').length")
              and pg.evaluate("getComputedStyle(document.querySelector('main strong')).textDecorationLine") == "underline")
        pg.click("#theme-toggle")
        check("browser: first click on the theme button changes the theme and is stored",
              html.get_attribute("data-theme") == "dark" and pg.evaluate("Object.keys(localStorage).filter(k => k.endsWith(':theme')).length") == 1)
        pg.click("#appearance-open")
        check("browser: appearance popover opens", pg.locator("#appearance").is_visible())
        pg.click('.swatch[data-palette="ocean"]')
        pg.click('[data-fs-step="1"]')
        bg_ocean = pg.evaluate("getComputedStyle(document.body).backgroundColor")
        pg.keyboard.press("Escape")
        check("browser: palette + text size apply, Escape closes the popover",
              html.get_attribute("data-palette") == "ocean" and html.get_attribute("data-fs") == "1" and not pg.locator("#appearance").is_visible())
        pg.reload()
        pg.wait_for_timeout(250)
        check("browser: theme, palette and text size persist across reloads without a flash script error",
              html.get_attribute("data-theme") == "dark" and html.get_attribute("data-palette") == "ocean"
              and html.get_attribute("data-fs") == "1" and pg.evaluate("getComputedStyle(document.body).backgroundColor") == bg_ocean)
        check("browser: nothing is marked read just by opening a page", pg.locator("#toc a.read").count() == 0)
        pg.evaluate("document.getElementById('sec-2-2-1').scrollIntoView({behavior: 'instant'})")
        pg.wait_for_timeout(250)
        check("browser: scrollspy marks the current section", "2.2.1" in (pg.locator("#toc a.current").first.text_content() or ""))
        pg.click('#toc a[href$="#sec-2-2-2"]')
        pg.wait_for_timeout(300)
        top = pg.evaluate("document.getElementById('sec-2-2-2').getBoundingClientRect().top")
        check("browser: a TOC link lands its heading just below the top bar and makes it current",
              60 <= top <= 110 and (pg.locator("#toc a.current").first.text_content() or "").startswith("2.2.2"), top)
        for sid in ("2-1", "2-2", "2-2-1", "2-2-2", "2-2-2-1", "2-3"):
            pg.evaluate("id => document.getElementById('sec-' + id).scrollIntoView({behavior:'instant'})", sid)
            pg.wait_for_timeout(950)
        pg.evaluate("window.scrollTo({top: document.documentElement.scrollHeight, behavior: 'instant'})")
        pg.wait_for_timeout(350)
        label = pg.locator(".book-progress .label").text_content() or ""
        check("browser: reaching the end marks the chapter's sections read and fills its progress segment",
              "6" in label and "12" in label and pg.locator('.toc-ch[data-id="2"] .toc-count').text_content() == "\u2713"
              and pg.evaluate("document.querySelector('.book-progress .seg[data-id=\"2\"] i').style.width") == "100%", label)
        check("browser: page progress bar reaches 100; the last section is current at the end of the page",
              pg.get_attribute("#progress", "aria-valuenow") == "100"
              and (pg.locator("#toc a.current").first.text_content() or "").startswith("2.3"))
        pg.fill("#toc-filter", "เบส")
        visible = pg.evaluate("[...document.querySelectorAll('.toc-ch')].filter(c => !c.hidden).map(c => c.dataset.id)")
        check("browser: TOC filter narrows to matching chapters and expands them", visible == ["3"]
              and pg.locator('.toc-ch[data-id="3"]').get_attribute("class").find("collapsed") < 0, visible)
        pg.fill("#toc-filter", "zzzz")
        check("browser: empty filter result is explained", pg.locator(".toc-empty").is_visible())
        pg.fill("#toc-filter", "")
        pg.click('.toc-ch[data-id="4"] .twisty')
        check("browser: chapters expand and collapse", pg.locator('.toc-ch[data-id="4"] .twisty').get_attribute("aria-expanded") == "true")
        pg.click("#toc-open")
        check("browser: the sidebar can be hidden on wide screens", "toc-hidden" in (html.get_attribute("class") or ""))
        pg.click("#toc-open")
        pg.goto(base + "/ch-3.html")
        pg.wait_for_timeout(250)
        check("browser: code blocks get a copy button; figures follow the palette",
              pg.locator("main pre .copy-btn").count() == 1
              and pg.evaluate("getComputedStyle(document.querySelector('figure svg rect')).fill") != "rgb(0, 0, 0)")
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(250)
        check("browser: index shows per-chapter progress and offers to continue reading",
              pg.locator("#resume-link").is_visible() and "6/6" in (pg.locator('.agenda-ch[data-id="2"] .agenda-progress').text_content() or "")
              and pg.locator(".agenda-secs a.read").count() == 6)
        pg.once("dialog", lambda d: d.accept())
        pg.click("#appearance-open")
        pg.click("#reset-progress")
        check("browser: reading progress can be reset", pg.locator(".agenda-secs a.read").count() == 0 and not pg.locator("#resume-link").is_visible())
        pg.goto(base + "/index.html")
        pg.click('.agenda-secs a[href="ch-2.html#sec-2-3"]')
        pg.wait_for_timeout(1400)
        check("F6: a direct TOC jump never credits unseen earlier sections",
              not pg.locator('#toc a.read:not([href$="#sec-2-3"])').count(), pg.locator("#toc a.read").all_text_contents())
        ctx.close()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, color_scheme="dark", reduced_motion="reduce")
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/ch-1.html")
        pg.wait_for_timeout(300)
        box = pg.locator("#toc").bounding_box()
        check("mobile: follows the system dark theme; sidebar starts off-canvas", pg.locator("html").get_attribute("data-theme") == "dark" and box["x"] + box["width"] <= 1)
        pg.click("#toc-open")
        pg.wait_for_timeout(300)
        check("mobile: drawer opens with a scrim", pg.locator("#toc").bounding_box()["x"] >= 0 and pg.locator(".scrim").is_visible())
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        check("mobile: Escape closes the drawer", not pg.locator(".scrim").is_visible())
        check("mobile: no horizontal overflow", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        pg2 = ctx.new_page()
        pg2.goto(base + "/ch-2.html")
        pg2.wait_for_timeout(200)
        fig = pg2.evaluate("(() => { const s = document.querySelector('figure svg'); if (!s) return null; const f = s.closest('figure');"
                           " return [s.getBoundingClientRect().width, f.scrollWidth > f.clientWidth + 1, getComputedStyle(f).overflowX,"
                           " document.documentElement.scrollWidth <= window.innerWidth + 1]; })()")
        check("mobile: a figure keeps a legible size and scrolls inside its own frame, not the page",
              fig is not None and fig[0] >= 470 and fig[1] and fig[2] == "auto" and fig[3], fig)
        pg2.close()
        pg.evaluate("window.scrollTo({top: document.documentElement.scrollHeight, behavior: 'instant'})")
        pg.wait_for_timeout(350)
        check("mobile: a chapter without subsections is tracked through its h1 anchor",
              pg.evaluate("JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k => k.endsWith(':read')))).includes('1')"))
        check("browser: no console or page errors", not errors, errors[:3])
        ctx.close()
        # hover on the primary button must not touch the colour pair that was solved for contrast
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, color_scheme="light", reduced_motion="reduce")
        pg = ctx.new_page()
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(250)
        bg = pg.evaluate("getComputedStyle(document.getElementById('start-link')).backgroundColor")
        pg.hover("#start-link")
        pg.wait_for_timeout(150)
        st = pg.evaluate("(() => { const s = getComputedStyle(document.getElementById('start-link')); return [s.backgroundColor, s.filter, s.boxShadow]; })()")
        check("browser: hovering the primary button keeps its colours (ring only)", st[0] == bg and st[1] == "none" and st[2] != "none", st)
        ctx.close()
        # JavaScript off + system dark theme: the page still follows the system
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, color_scheme="dark", java_script_enabled=False)
        pg = ctx.new_page()
        pg.goto(base + "/ch-2.html")
        pg.wait_for_timeout(250)
        rgb = [int(x) for x in re.findall(r"\d+", pg.evaluate("getComputedStyle(document.body).backgroundColor"))[:3]]
        check("no-JS: dark system theme is followed, every TOC entry is visible", max(rgb) < 80
              and pg.locator('.toc-ch[data-id="3"] ol a').first.is_visible(), rgb)
        ctx.close()
        # ids renumbered after a reader stored progress: the marks move with the content
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, reduced_motion="reduce")
        pg = ctx.new_page()
        rbase = (Path(renumbered) / "book").as_uri()
        pg.goto(rbase + "/ch-4.html")
        pg.wait_for_timeout(250)
        pg.evaluate("""() => { const k = Object.keys(localStorage).find(x => x.endsWith(':idEpoch')).replace(/idEpoch$/, '');
            localStorage.setItem(k + 'read', JSON.stringify(['3.1', '2.1', '4.2'])); localStorage.setItem(k + 'last', JSON.stringify({href: 'ch-3.html#sec-3-1', id: '3.1', title: 'x'}));
            localStorage.removeItem(k + 'idEpoch'); }""")
        pg.reload()
        pg.wait_for_timeout(300)
        got = pg.evaluate("""() => { const g = n => JSON.parse(localStorage.getItem(Object.keys(localStorage).find(x => x.endsWith(':' + n))));
            return [g('read'), g('last').href, g('idEpoch')]; }""")
        check("browser: stored reading progress follows a chapter renumbering (3 -> 4, 4 -> 5)",
              sorted(got[0])[:3] == ["2.1", "4.1", "5.2"] and got[1] == "ch-4.html#sec-4-1" and got[2] == 1, got)
        # Use a separate origin state and update the actual book under an existing reader.
        ctx = browser.new_context(viewport={"width": 1280, "height": 820}, reduced_motion="reduce")
        pg = ctx.new_page()
        pg.goto(base + "/ch-4.html#sec-4-2")
        pg.wait_for_timeout(1050)
        pg.goto(base + "/index.html")
        resume = pg.locator("#resume-link")
        assert resume.is_visible() and resume.get_attribute("href").endswith("#sec-4-2")
        other = project("browser-same-title")
        assert build(other)[0] == 0
        other_page = ctx.new_page()
        other_page.goto(Path(other, "book/index.html").as_uri())
        check("browser: independent books with identical titles cannot share Continue reading",
              not other_page.locator("#resume-link").is_visible() and not other_page.locator(".agenda-secs a.read").count())
        # Simulate two pre-upgrade books which once shared one title-derived key.
        pg.evaluate("""() => localStorage.setItem('hbk:old-title:L2:last',
            JSON.stringify({href: 'ch-4.html#sec-4-2', id: '4.2'}))""")
        for i in (1, 2):
            legacy = project(f"browser-old-title-{i}")
            write(page(legacy, "assets/book-data.js"), 'window.BOOK = {"slug":"old-title"};')
            assert build(legacy)[0] == 0
            other_page.goto(Path(legacy, "book/index.html").as_uri())
            check(f"browser: legacy progress belongs only to the first upgraded book ({i})",
                  other_page.locator("#resume-link").is_visible() == (i == 1))
        other_page.close()
        set_config(root, level=1)
        copy_drafts(root, 1)
        sync(root, "--plan")
        assert build(root)[0] == 0
        pg.reload()
        check("R5: a reader switching levels starts with independent progress",
              not resume.is_visible() and not pg.locator(".agenda-secs a.read").count())
        set_config(root, level=2)
        assert build(root)[0] == 0
        pg.reload()
        check("R5: returning to an edition restores the prior location", resume.is_visible())
        plan = load_plan(root)
        full_plan = read(plan_path(root))
        original = Path(root, "sources/ch4/4 normal.md")
        notes = Path(extraction(root, "ch4/4-normal.md"))
        source_bytes, note_bytes = original.read_bytes(), notes.read_bytes()
        plan["chapters"] = plan["chapters"][:3]
        save_plan(root, plan)
        original.unlink()
        sync(root, "--sources")
        assert build(root)[0] == 0
        pg.reload()
        check("R5: removed chapter cannot appear in Continue reading", not resume.is_visible())
        original.write_bytes(source_bytes)
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_bytes(note_bytes)
        restored = json.loads(full_plan)
        for sec in restored["chapters"][3]["sections"]:
            sec["learning_goals"] = ["concept"]
        save_plan(root, restored)
        sync(root, "--plan")
        touch_draft(root, "4")
        assert build(root)[0] == 0
        pg.reload()
        check("R5: restoring a deleted ID cannot revive the old reading position",
              not resume.is_visible() and not pg.locator('.agenda-secs a.read[href$="#sec-4-2"]').count())
        ctx.close()
        browser.close()


def t_review_fixes():
    """Cases from the 2.0.0 review, using real CLI entry points in disposable books."""
    from pathlib import Path
    rel = "sources/ch2/2.1 central.md"
    note = ".book-state/extractions/ch2/2.1-central.md"
    root = project("review-snapshot")
    path = Path(root, note)
    unsigned = re.sub(r"(?m)^sha256: .*\n", "", read(path))
    path.write_text(unsigned, encoding="utf8")
    job = next(i for i in scan(root)["extract"] if i["path"] == rel)
    check("review F1: notes without a source snapshot go back for reading",
          job["reason"] == "unverified" and "extraction.snapshot" in codes(sync(root, "--stamp")[1]))
    unsigned = unsigned.replace("---\nsource:", "---\nread_id: " + job["read_id"] + "\nsource:")
    write(path, unsigned)
    source = Path(root, rel)
    original = read(source)
    write(source, original.replace("# ", "# Updated ", 1))
    rc, y = sync(root, "--stamp", "--plan")
    check("review F1: a same-line edit after reading blocks stamp and planning",
          rc == 1 and "extraction.snapshot" in codes(y) and "write" not in y and read(path) == unsigned
          and [j["path"] for j in scan(root)["extract"]] == [rel], y)
    write(source, original)
    check("review F1: a matching snapshot can be stamped",
          sync(root, "--stamp")[0] == 0 and "sha256: " + job["read_id"] in read(path) and "read_id:" not in read(path))

    def part(root, n, label, **kwargs):
        data = {"mode": "cross" if label == "cross" else "chapter", "level": 2, "findings": [], **kwargs}
        write(Path(root, ".book-state/audits", f"audit-{n}.part-{label}.json"), json.dumps(data))

    root = project("review-roles")
    build(root)
    part(root, 1, "ch-2", chapter="1")
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "2")
    check("review F2: a chapter 1 verdict in the chapter 2 slot cannot clear chapter 2",
          rc == 0 and y["audit"]["summary"]["critical"] == 1, y)
    root = project("review-dispute")
    build(root)
    audit_with_finding(root)
    part(root, 2, "ch-2", chapter="2", prior=[{"id": "F1", "resolution": "still_open"}])
    part(root, 2, "cross", prior=[{"id": "F1", "resolution": "fixed"}])
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "2", "cross")
    check("review F2: a cross-review cannot override the chapter owner's open finding",
          rc == 0 and y["audit"]["carried"] == 1 and y["audit"]["summary"]["critical"] == 1, y)

    root = project("review-decision")
    build(root)
    audit_with_finding(root)
    args = ("--set-audit", "approved", "--confirm", "A1-B1")
    user_decision(root, "แก้ A1-B1 F1", "Stop")
    user_decision(root, "ยังไม่ต้องแก้ A1-B1 F1")
    check("review F3: neither reference alone, unrelated event nor negative prompt grants approval",
          codes(sync(root, *args)[1]) == ["audit.decision"])
    user_decision(root, "แก้ A1-B1 F1")
    proof = Path(root, ".book-state/audits/decision.json")
    data = json.loads(read(proof))
    write(proof, json.dumps(dict(data, at=0)))
    check("review F3: an expired user decision is refused", codes(sync(root, *args)[1]) == ["audit.decision"])
    user_decision(root, "แก้ A1-B1 F1")
    old = read(Path(root, note))
    write(Path(root, note), old + "\nเปลี่ยนบันทึก\n")
    check("review F3: changed extraction blocks start even after an explicit decision",
          codes(sync(root, *args)[1]) == ["audit.stale"])
    write(Path(root, note), old)
    user_decision(root, "แก้ A1-B1 F1")
    check("review F3: approval consumes the decision", sync(root, *args)[0] == 0 and not proof.exists())
    part(root, 1, "recheck", mode="recheck", batch="A1-B9", results=[{"id": "F1", "resolution": "fixed"}])
    check("review F3: verdict for another batch cannot close a finding",
          codes(sync(root, "--merge-audit")[1]) == ["audit.recheck"])
    source = Path(root, rel)
    old = read(source)
    write(source, old + " changed")
    check("review F3: a new source version blocks both resume and recheck",
          "audit.stale" in codes(sync(root, "--set-audit", "approved")[1]) and
          "audit.stale" in codes(recheck(root, 1, "fixed")[1]))
    write(source, old)
    edit(page(root, "ch-2.html"), 'id="sec-2-2-1"', 'id="wrong"')
    check("review F3: recheck validates the actual pages before closing",
          "audit.validation" in codes(recheck(root, 1, "fixed")[1]) and scan(root)["audit"]["status"] == "approved")

    root = project("review-dependencies")
    build(root)
    part(root, 1, "ch-2", chapter="2", findings=[
        {"type": "coverage", "severity": "major", "description": "missing detail", "location": "ch-2.html#sec-2-1"},
        {"type": "accuracy", "severity": "minor", "description": "imprecise", "location": "ch-2.html#sec-2-2"}])
    sync(root, "--merge-audit", "--mode", "scope", "--expect", "2")
    user_decision(root, "แก้ A1-B1 F1")
    check("review F3: a decision for one item cannot approve two",
          codes(sync(root, *args)[1]) == ["audit.decision"])
    assert sync(root, *args, "--findings", "F1")[0] == 0
    plan = load_plan(root)
    section(plan, "2.1")["notes"] = "include conditions"
    save_plan(root, plan)
    touch_draft(root, "2")
    check("review F3: a scoped plan correction can update its chapter",
          sync(root, "--set-audit", "approved")[0] == 0)
    touch_draft(root, "3")
    check("review F3: a plan correction cannot mask unrelated draft edits",
          codes(sync(root, "--set-audit", "approved")[1]) == ["audit.stale"])

    root = project("review-duplicate")
    dup = "sources/ch2/2.4 duplicate.md"
    duplicate_note = Path(root, note.replace("2.1-central", "2.4-duplicate"))
    shutil.copyfile(Path(root, rel), Path(root, dup))
    write(duplicate_note, read(Path(root, note)).replace(rel, dup))
    plan = load_plan(root)
    section(plan, "2.1").setdefault("merged", []).append("ext:ch2/2.4-duplicate.md#U1-U5")
    save_plan(root, plan)
    rc, y = build(root)
    check("review F4: the duplicate is covered before deletion", rc == 0, y)
    Path(root, dup).unlink()
    state = scan(root).get("state", {})
    rc, y = sync(root, "--sources")
    check("review F4: deletion of an identical copy is not a rename",
          state.get("stale") == ["ch2/2.4-duplicate.md"] and rc == 0 and not duplicate_note.exists()
          and Path(root, note).is_file() and Path(root, rel).is_file(), (state, y))
    rc, y = sync(root, "--plan")
    check("review F4: references to deleted evidence block planning", rc == 1 and
          any("2.4-duplicate.md" in p["detail"] for p in y["problems"]), y)

    root = project("review-stage")
    assert build(root)[0] == 0
    def snapshot():
        return {p: p.read_bytes() for folder in ("book", ".book-state") for p in Path(root, folder).rglob("*") if p.is_file()}
    edit(draft(root, "2"), 'id="sec-2-2-1"', 'id="wrong"')
    before = snapshot()
    for flags in (("--check",), ()):
        rc, y = build(root, *flags)
        check(f"review F5: build {flags} rejects a broken anchor and preserves files byte for byte",
              rc == 1 and "book.anchor" in codes(y, "errors") and not y.get("written") and before == snapshot(), y)

    root = project("review-budget")
    build(root)
    set_config(root, raw={"audit": {"max_source_spot_checks": 1}})
    check("review F7: one check across four chapters", sum(scan(root)["audit"]["spot_checks"].values()) == 1)
    scope = J(run("scan_sources.py", "--status", "--audit-chapters", "4", "2", root=root))
    check("review F7: a partial audit shares its budget in plan order",
          scope["audit"]["spot_checks"] == {"2": 1, "4": 0}, scope)
    set_config(root, raw={"audit": {"max_source_spot_checks": 0}})
    part(root, 1, "ch-2", chapter="2", sourceReads=[{"file": rel, "loc": "1", "why": "sample"}])
    rc, y = sync(root, "--merge-audit", "--mode", "scope", "--expect", "2")
    check("review F7: zero disables spot checks and an overrun cannot be clean",
          sum(scan(root)["audit"]["spot_checks"].values()) == 0 and rc == 0 and y["audit"]["summary"]["critical"] == 1, y)


def t_round_two():
    """Regression tests for the second review of Codex Book Kit 2.0.0."""
    from pathlib import Path
    def ready(name):
        root = project("round2-" + name)
        assert build(root)[0] == 0 and validate(root)[0] == 0
        return root

    def submit(root, n, label, **fields):
        data = dict(mode="chapter" if label.startswith("ch-") else label, level=2, findings=[],
                    snapshot=scan(root)["audit_snapshot"])
        if label.startswith("ch-"):
            data["chapter"] = label[3:]
        data.update(fields)
        path = Path(root, f".book-state/audits/audit-{n}.part-{label}.json")
        write(path, json.dumps(data))
        return path

    def approve(root):
        assert audit_with_finding(root)[0] == 0
        user_decision(root, "แก้ A1-B1 F1")
        assert sync(root, *approval)[0] == 0

    approval = ("--set-audit", "approved", "--confirm", "A1-B1", "--findings", "F1")
    merge = ("--merge-audit", "--mode", "scope", "--expect", "2")
    fixed = [{"id": "F1", "resolution": "fixed"}]
    root = ready("snapshot")
    part = submit(root, 1, "ch-2")
    before = part.read_bytes()
    source = Path(root, "sources/ch2/2.1 central.md")
    original = read(source)
    edit(source, "point 1", "changed point 1")
    rc, y = sync(root, *merge)
    check("R1: a source changed after inspection prevents a clean report and preserves the part",
          rc == 1 and "audit.snapshot" in codes(y) and part.read_bytes() == before
          and not part.with_name("audit-1.json").exists(), y)
    write(source, original)
    obj = json.loads(read(part))
    obj.pop("snapshot")
    part.write_text(json.dumps(obj), encoding="utf8")
    check("R1: missing snapshot must not pass", "audit.snapshot" in codes(sync(root, *merge)[1]))
    part.write_bytes(before)
    assert sync(root, *merge)[1]["audit"]["status"] == "clean"
    edit(source, "point 1", "new point 1")
    a = scan(root)["audit"]
    check("R1: old clean result is historical after a source change",
          a["status"] == "stale" and a["previous_status"] == "clean", a)
    submit(root, 2, "ch-2")
    check("R1: the newest snapshot alone cannot certify an outdated book",
          "audit.validation" in codes(sync(root, *merge)[1]))

    root = ready("revert")
    approve(root)
    fragment = draft(root, "2")
    old = read(fragment)
    edit(fragment, "ทุกค่ามีส่วนกำหนดผลลัพธ์", "ทุกค่ามีผลต่อค่าเฉลี่ย")
    assert build(root)[0] == 0
    part = submit(root, 1, "recheck", batch="A1-B1", results=fixed)
    write(fragment, old)
    assert build(root)[0] == 0
    rc, y = sync(root, "--merge-audit", "--audit", "1")
    check("R1: restoring an old draft after inspection voids the recheck",
          rc == 1 and "audit.snapshot" in codes(y) and part.exists()
          and json.loads(read(part.with_name("audit-1.json")))["status"] == "approved", y)

    root = ready("scope")
    submit(root, 1, "ch-2", findings=[{"severity": "major", "type": "coverage", "description": "gap",
                                       "location": "ch-2.html#sec-2-1", "suggested_fix": "fill"}])
    assert sync(root, *merge)[0] == 0
    user_decision(root, "แก้ A1-B1 F1")
    assert sync(root, *approval)[0] == 0
    plan = load_plan(root)
    for sid in ("2.1", "3.3"):
        section(plan, sid)["notes"] = "change " + sid
    save_plan(root, plan)
    sync(root, "--plan")
    for cid in ("2", "3"):
        touch_draft(root, cid)
    published = Path(page(root, "ch-3.html"))
    old = published.read_bytes()
    check("R2: unrelated plan and draft changes block resume",
          "audit.stale" in codes(sync(root, "--set-audit", "approved")[1]))
    rc, y = build(root)
    check("R2: out-of-scope changes cannot be published or signed off",
          rc == 1 and "audit.stale" in codes(y, "errors") and old == published.read_bytes()
          and "audit.stale" in codes(recheck(root, 1, "fixed")[1]), y)

    root = ready("case")
    path = Path(page(root, "ch-2.html"))
    changed = path.with_name("Ch-2.html")
    path.rename(changed)
    rc, y = build(root)
    check("R3: case-only filename change on disk preserves unchanged chapter",
          rc == 0 and path.exists() and validate(root)[0] == 0, y)
    plan = load_plan(root)
    plan["chapters"][1]["page"] = changed.name
    save_plan(root, plan)
    touch_draft(root, "2")
    rc, y = build(root)
    check("R3: case-only change in the plan preserves changed chapter and links",
          rc == 0 and changed.is_file() and validate(root)[0] == 0, y)
    plan["chapters"][0]["page"] = "ch-2.html"
    save_plan(root, plan)
    check("R3: ambiguous output names rejected before publication",
          "plan.page" in codes(build(root)[1], "errors") and changed.is_file())

    root = ready("assets")
    page2 = Path(page(root, "ch-2.html"))
    good = page2.read_bytes()
    edit(page2, "หารด้วยจำนวนข้อมูล", "คูณด้วยจำนวนข้อมูล")
    check("R4: changed learner text fails even with untouched metadata", "book.content" in codes(validate(root)[1]))
    page2.write_bytes(good)
    edit(page2, "</article>", "<p>ข้อความที่แทรกเพิ่ม</p></article>")
    check("R4: unexpected text outside the original fragment is detected",
          "book.output_changed" in codes(validate(root)[1]))
    page2.write_bytes(good)
    shutil.copytree(TEMPLATES, Path(root, "templates"))
    shell = Path(root, "templates/chapter-shell.html")
    edit(shell, "assets/app.js", "assets/ap.js")
    for flags in (("--check",), ()):
        rc, y = build(root, *flags)
        check(f"R4: broken script {flags} rejected before publishing",
              rc == 1 and "asset.missing" in codes(y, "errors") and page2.read_bytes() == good, y)
    edit(shell, "assets/ap.js", "assets/app.js")
    edit(shell, "assets/style.css", "assets/missing.css")
    check("R4: broken stylesheet also blocks the candidate", "asset.missing" in codes(build(root)[1], "errors"))
    Path(page(root, "assets/app.js")).unlink()
    check("R4: verify published dependencies after build", "asset.missing" in codes(validate(root)[1]))

    root = ready("cancel")
    audit_with_finding(root)
    user_decision(root, "แก้ A1-B1 F1")
    user_decision(root, "ยังไม่แก้")
    check("R6: cancellation voids earlier receipt immediately, even before decline is recorded",
          not Path(root, ".book-state/audits/decision.json").exists() and
          "audit.decision" in codes(sync(root, *approval)[1]))
    user_decision(root, "แก้ A1-B1 F1")
    user_decision(root, "ยกเลิก A2-B1")
    check("R6: a cancellation for another batch does not revoke a fresh choice", sync(root, *approval)[0] == 0)

    first = submit(root, 1, "recheck", batch="A1-B1", results=fixed)
    second = submit(root, 2, "ch-3")
    files = [first, second, first.with_name("audit-1.json")]
    before = [f.read_bytes() for f in files]
    check("R7: no implicit merge and no superseding a pending recheck",
          "audit.pending_parts" in codes(sync(root, "--merge-audit")[1])
          and "audit.pending_parts" in codes(sync(root, "--merge-audit", "--audit", "2")[1])
          and before == [f.read_bytes() for f in files])
    rc, y = sync(root, "--merge-audit", "--audit", "1")
    check("R7: explicitly merge the recheck while preserving other evidence",
          rc == 0 and y["audit"]["status"] == "applied" and not first.exists() and second.read_bytes() == before[1], y)
    check("R7: the remaining round is still usable", sync(root, "--merge-audit", "--audit", "2")[0] == 0)
    for level in (1, 2):
        text = read(Path(HERE, f"fixtures/drafts/L{level}/ch-2.html"))
        explanation = text.split('data-supplement="S-2.2.2.1-a">')[1].split("</div>")[0]
        check(f"R8: level {level} distinguishes total squared distance and average over repeated samples",
              all(term in explanation for term in ("ผลรวม", "ต่ำที่สุด", "μ", "เฉลี่ย", "อิสระ", "สุ่ม"))
              and "เสมอ" not in explanation)


def t_round_three():
    """Resume, per-section approval, inspection evidence and publication integrity."""
    from pathlib import Path
    def ready(name):
        root = project("round3-" + name)
        assert build(root)[0] == 0 and validate(root)[0] == 0
        return root

    def submit(root, n, label, **fields):
        data = dict(mode="chapter" if label.startswith("ch-") else label, level=2, findings=[],
                    snapshot=scan(root)["audit_snapshot"])
        if label.startswith("ch-"):
            data["chapter"] = label[3:]
        data.update(fields)
        path = Path(root, f".book-state/audits/audit-{n}.part-{label}.json")
        write(path, json.dumps(data))
        return path

    approval = ("--set-audit", "approved", "--confirm", "A1-B1", "--findings", "F1")
    merge = ("--merge-audit", "--mode", "scope", "--expect", "2")
    fixed = [{"id": "F1", "resolution": "fixed"}]
    root = ready("resume")
    touch_draft(root, "3")
    assert build(root)[0] == 0
    published = Path(page(root, "ch-3.html"))
    before = published.read_bytes()
    src = Path(root, "sources/ch3/3 probability.md")
    notes = extraction(root, "ch3/3-probability.md")
    new = {1: "การสุ่มหมายเลขบัตร", 5: "การเลือกชมรมที่มีสมาชิกร่วมกัน"}
    for i, label in new.items():
        edit(src, f"- point {i} of", f"- point {i} {label} of")
    job = scan(root)["extract"][0]
    changed = re.sub(r"(?m)^sha256: .*$", "read_id: " + job["read_id"], read(notes))
    for i, label in new.items():
        changed = changed.replace(f"- teaches: point {i}\n", f"- teaches: point {i} {label}\n")
    write(notes, changed)
    assert sync(root, "--stamp")[0] == 0 and sync(root, "--plan")[0] == 0
    fragment = draft(root, "3")
    def revise(sid, label):
        heading = re.search(fr'id="sec-3-{sid}".*?</h2>', read(fragment)).group()
        edit(fragment, heading, heading + f"\n<p>{label}</p>")
    revise(1, new[1])
    check("S1: partial draft survives scan and re-plan as unfinished",
          "3" in scan(root)["level"]["write_delta"] and sync(root, "--plan")[1]["write"])
    check("S1: a partial save cannot replace the last complete page",
          "draft.stale" in codes(build(root)[1], "errors") and published.read_bytes() == before)
    edit(fragment, 'rev="1"', 'rev="2"')
    check("S1: bumping rev alone cannot cover the untouched second assignment",
          "draft.stale" in codes(build(root, "--check")[1], "errors")
          and "3" in scan(root)["level"]["write_delta"])
    revise(2, new[5])
    check("S1: finishing both sections with a new revision permits publication",
          build(root)[0] == 0 and validate(root)[0] == 0 and all(x in read(published) for x in new.values()))

    root = ready("scope")
    findings = [dict(severity="major", type="clarity", location="ch-2.html#sec-" + loc,
                     description="clarify " + loc) for loc in ("2-1", "2-2-1")]
    submit(root, 1, "ch-2", findings=findings)
    assert sync(root, *merge)[0] == 0
    user_decision(root, "แก้ A1-B1 F1")
    assert sync(root, *approval)[0] == 0
    published = Path(page(root, "ch-2.html"))
    before = published.read_bytes()
    fragment = draft(root, "2")
    edit(fragment, "ทุกค่ามีส่วนกำหนดผลลัพธ์", "ทุกค่ามีผลต่อค่าเฉลี่ย")
    allowed = read(fragment)
    edit(fragment, "คำนวณง่าย", "หาค่าได้ง่าย")
    check("S2: a different subsection of the same chapter blocks resume",
          "audit.stale" in codes(sync(root, "--set-audit", "approved")[1]))
    check("S2: both preflight and publish protect the approved scope",
          all("audit.stale" in codes(build(root, *args)[1], "errors") for args in [("--check",), ()])
          and published.read_bytes() == before)
    check("S2: unrelated changes block recheck", "audit.stale" in codes(recheck(root, 1, "fixed")[1]))
    write(fragment, allowed)
    edit(fragment, '<div class="callout summary">', '<div class="callout summary"><p>extra</p>')
    check("S2: summary changes need separate scope", "audit.stale" in codes(build(root)[1], "errors"))
    write(fragment, allowed)
    assert build(root)[0] == 0
    rc, y = recheck(root, 1, "fixed")
    check("S2: only the approved section can be resolved", rc == 0 and y["audit"]["status"] == "pending_approval", y)

    root = ready("missing")
    submit(root, 1, "cross")
    assert sync(root, *merge, "cross")[0] == 0
    user_decision(root, "แก้ A1-B1 F1")
    rc, y = sync(root, *approval)
    check("S3: approval identifies the missing inspection", rc == 0 and y["audit"].get("replacementParts") == ["ch-2"], y)
    check("S3: a verdict alone cannot replace an omitted inspection",
          "audit.replacement" in codes(recheck(root, 1, "fixed")[1]))
    evidence = dict(mode="chapter", chapter="2", level=2, snapshot=scan(root)["audit_snapshot"],
                    batch="A1-B1", findings=[])
    def replace_part(**changes):
        submit(root, 1, "recheck", batch="A1-B1", results=fixed,
               replacementParts={"ch-2": dict(evidence, **changes)})
        return sync(root, "--merge-audit", "--audit", "1")
    for field, value in (("mode", "cross"), ("level", 1), ("snapshot", "old"), ("batch", "A1-B2")):
        check("S3: reject incorrect " + field, "audit.replacement" in codes(replace_part(**{field: value})[1]))
    rc, y = replace_part(findings=findings[:1])
    report = json.loads(read(Path(root, ".book-state/audits/audit-1.json")))
    check("S3: store replacement and present its new finding for approval",
          rc == 0 and y["audit"]["status"] == "pending_approval"
          and report["replacementParts"]["A1-B1"]["ch-2"]["findings"] == findings[:1]
          and len(report["findings"]) == 2, y)

    root = ready("missing-cross")
    submit(root, 1, "ch-2")
    assert sync(root, *merge, "cross")[0] == 0
    check("T5: a missing cross pass is not counted", scan(root)["audit"]["cross_checked"] is False)
    user_decision(root, "แก้ A1-B1 F1")
    assert sync(root, *approval)[0] == 0
    submit(root, 1, "recheck", batch="A1-B1", results=fixed,
           replacementParts={"cross": dict(mode="cross", level=2, batch="A1-B1",
                                            snapshot=scan(root)["audit_snapshot"], findings=[])})
    rc, y = sync(root, "--merge-audit", "--audit", "1")
    check("S3: an actual matching cross pass can close the missing part", rc == 0 and y["audit"]["status"] == "applied", y)
    check("T5: a replacement cross pass counts after verification", scan(root)["audit"]["cross_checked"] is True)

    root = ready("slice")
    submit(root, 1, "ch-2")
    old = scan(root)["audit_snapshot"]
    evidence_path = Path(root, ".book-state/plan/slices/ch-2.json")
    data = json.loads(read(evidence_path))
    data["chapter"]["sections"].pop()
    data["units"].pop("2.3")
    write(evidence_path, json.dumps(data))
    check("S4: editing the auditor's evidence invalidates earlier results",
          old != scan(root)["audit_snapshot"] and "audit.snapshot" in codes(sync(root, *merge)[1]))
    submit(root, 1, "ch-2")
    check("S4: even a fresh inspection cannot certify truncated evidence",
          "audit.slice" in codes(validate(root)[1]) and "audit.slice" in codes(sync(root, *merge)[1]))
    submit(root, 1, "ch-2", findings=findings)
    check("S4: findings from incomplete evidence cannot receive approval", "audit.slice" in codes(sync(root, *merge)[1]))
    assert sync(root, "--plan")[0] == 0
    submit(root, 1, "ch-2")
    check("S4: regenerating the slice permits a new review", sync(root, *merge)[1]["audit"]["status"] == "clean")

    root = ready("render")
    before = read(draft(root, "2"))
    set_config(root, title="อ่านสถิติ", palette="ocean")
    status = scan(root)
    check("S5: title and palette require only a render", status.get("render", {}).get("required")
          and not status["level"]["write_delta"])
    rc, y = validate(root)
    check("S5: stale UI reports both actual and configured palette", rc == 1 and "book.render_stale" in codes(y)
          and y["stats"]["palette"] == "notebook" and y["stats"]["configuredPalette"] == "ocean", y.get("stats"))
    submit(root, 1, "ch-2")
    check("S5: an old title and palette block a clean report", "audit.validation" in codes(sync(root, *merge)[1]))
    check("S5: rebuild refreshes metadata without rewriting drafts",
          build(root)[0] == 0 and validate(root)[0] == 0 and not scan(root).get("render")
          and before == read(draft(root, "2")) and 'data-palette="ocean"' in read(page(root, "index.html")))

    root = ready("assets")
    shutil.copytree(TEMPLATES, Path(root, "templates"))
    for filename in ("app.js", "style.css"):
        path = Path(root, "templates/assets", filename)
        deployed = Path(page(root, "assets/" + filename))
        original, old = path.read_bytes(), deployed.read_bytes()
        write(path, "  \n")
        check("S6: empty " + filename + " rejected before publication",
              all("asset.empty" in codes(build(root, *args)[1], "errors") for args in [("--check",), ()])
              and deployed.read_bytes() == old)
        path.write_bytes(original)
        write(deployed, " \n")
        check("S6: deployed " + filename + " checked against asset digest", "asset.changed" in codes(validate(root)[1]))
        deployed.write_bytes(old)
    data_path = Path(page(root, "assets/book-data.js"))
    old = data_path.read_bytes()
    for field in ("all", "sections", "t"):
        obj = json.loads(old.decode("utf8").split("=", 1)[1].strip().rstrip(";"))
        if field == "all":
            obj = {}
        elif field == "sections":
            obj[field].pop()
        else:
            obj[field].pop("copy")
        write(data_path, "window.BOOK = " + json.dumps(obj) + ";\n")
        check("S6: detect incomplete metadata " + field, "asset.invalid" in codes(validate(root)[1]))
    data_path.write_bytes(old)
    check("S6: intact assets validate", validate(root)[0] == 0)


def t_210():
    from pathlib import Path
    root = project("210-paths")
    paths = {
        "วิชาสถิติ/Unit 02/Section 2.2/Chapter2.2.01.md": ("2", "2.2.1"),
        "Section 3.2.4.md": ("3", "3.2.4"),
        "หน่วยที่ ๔/หัวข้อ ๒/หัวข้อ ๓/notes.md": ("4", "4.2.3"),
        "Chapter 5/Section 1/Section 2/notes.md": ("5", "5.1.2"),
        "ch6/99 handout.md": ("6", None),
        "misc/unlabelled.md": (None, None),
    }
    for path in paths:
        write(Path(root, "sources", path), path)
    status = scan(root)
    actual = {x["path"][8:]: (x["chapter"], x.get("section_hint")) for x in status["extract"]}
    check("2.1: nested headings, local section labels, Thai digits and unnumbered lessons",
          actual == paths and status["unnumbered"]["files"] == ["sources/misc/unlabelled.md"], actual)

    root = project("210-move")
    build(root)
    target = Path(root, "sources/course/Unit 5/Section 5.1/notes.md")
    target.parent.mkdir(parents=True)
    Path(root, "sources/ch4/4 normal.md").rename(target)
    status = scan(root)
    check("2.1: a moved lesson tree reuses evidence and follows its new chapter",
          status["state"].get("renumber") == {"4": "5"} and not status["extract"]
          and sync(root, "--sources")[0] == 0 and sync(root, "--plan")[1]["write"] == {}
          and build(root)[0] == 0 and validate(root)[0] == 0 and Path(page(root, "ch-5.html")).exists(), status)

    root = project("210-legacy")
    src = Path(root, "sources/course/Section 7/notes.md")
    src.parent.mkdir(parents=True)
    Path(root, "sources/ch4/4 normal.md").rename(src)
    old = Path(extraction(root, "ch4/4-normal.md"))
    note = Path(extraction(root, "misc/notes.md"))
    write(note, read(old).replace("sources/ch4/4 normal.md", "sources/course/Section 7/notes.md"))
    old.unlink()
    edit(plan_path(root), "ch4/4-normal.md", "misc/notes.md", count=2)
    rc, result = sync(root, "--plan")
    check("2.1: a newly recognised path alone cannot renumber an existing book",
          rc == 0 and "4" in scan(root)["chapters"] and build(root)[0] == 0, result)

    goals = []
    for level in (1, 2):
        root = project(f"210-level{level}", level)
        path = draft(root, "2", level)
        text = read(path)
        i = text.index('id="sec-2-2-1"')
        write(path, text[:i] + text[i:].replace('class="callout example"', 'class="callout note"', 1))
        rc, result = build(root)
        check(f"2.1: L{level} builds with an unmarked illustration", rc == 0, result)
        status = scan(root)
        brief = Path(root, ".book-state/plan/slices/ch-2.json")
        goal = json.loads(read(brief))["reader_goal"]
        goals.append(goal)
        check(f"2.1: L{level} writer and auditor see the goal selected in status",
              status["config"]["reader_goal"] == goal and bool(goal))
        rc, report = validate(root)
        checks = [w["detail"] for w in report["warnings"] if w["code"] == "level.example_check"]
        check(f"2.1: L{level} only beginner procedures need a worked-example check",
              rc == 0 and (any("2.2.1" in c for c in checks) if level == 2 else not checks), checks)
    check("2.1: changing level changes reader goal", goals[0] != goals[1])
    review = project("210-recall", 1)
    edit(draft(review, "2", 1), ' <a href="#sec-2-2-1">2.2.1</a>', "")
    build(review)
    rc, report = validate(review)
    links = [w["detail"] for w in report["warnings"] if w["code"] == "level.recall_link"]
    check("2.1: review identifies a missing answer link by chapter and question",
          rc == 0 and len(links) == 1 and "ch-2.html" in links[0] and "question(s) 2." in links[0], links)
    before = brief.read_bytes()
    p = run("read_units.py", "--sections", "2.1", "2.2.1", root=root)
    data = J(p)
    check("2.1: bounded reading includes merged evidence and excludes siblings",
          p.returncode == 0 and list(data) == ["2.1", "2.2.1"] and len(data["2.1"]) == 6
          and "ext:ch2/2.3-review.md#U1" in data["2.1"]
          and list(data["2.2.1"]) == [f"ext:ch2/2.2-dispersion.md#U{i}" for i in range(3, 7)]
          and "quartile" in data["2.2.1"]["ext:ch2/2.2-dispersion.md#U3"] and brief.read_bytes() == before, data)
    check("2.1: out-of-slice requests return no partial evidence",
          all(r.returncode == 2 and not r.stdout for r in
              (run("read_units.py", "--sections", "2.1", sid, root=root) for sid in ("2.9", "3.1"))))
    edit(brief, "ext:ch2/2.1-central.md#U1\"", "ext:../README.md#U1\"")
    p = run("read_units.py", "--sections", "2.1", root=root)
    check("2.1: evidence must stay in extractions", p.returncode == 2 and "Invalid extraction path" in p.stderr, p.stderr)


def t_210_review():
    """Reproductions from REVIEW-2.1.0.md in isolated projects."""
    from pathlib import Path

    def move(root):
        for cid in (4, 3):
            source = next(Path(root, f"sources/ch{cid}").glob("*.md"))
            dest = Path(root, f"sources/ch{cid+1}/{cid+1} " + source.name.split(" ", 1)[1])
            dest.parent.mkdir(exist_ok=True)
            source.rename(dest)
        assert sync(root, "--sources")[0] == 0 and sync(root, "--plan")[0] == 0

    def part(root, number, label, **kwargs):
        body = dict(mode=label, level=2, findings=[])
        if label.startswith("ch-"):
            body.update(mode="chapter", chapter=label[3:])
        body.update(kwargs)
        path = Path(root, f".book-state/audits/audit-{number}.part-{label}.json")
        write(path, json.dumps(body))
        return path

    def insert(root, sid, message):
        path = draft(root, sid.split(".")[0])
        heading = re.search(fr'id="sec-{sid.replace(".", "-")}".*?</h2>', read(path)).group()
        edit(path, heading, heading + f"\n<p>{message}</p>")

    def bump_only(root, cid):
        # Unlike touch_draft, make no attestation about unchanged sections.
        path = draft(root, cid)
        text = re.sub(r'(level="2")(?: rev="(\d+)")? -->',
                      lambda m: f'{m[1]} rev="{int(m[2] or 0) + 1}" -->', read(path), count=1)
        write(path, text)

    root = project("210-scope")
    set_config(root, raw={"audit": {"max_source_spot_checks": 0}})
    assert build(root)[0] == 0
    finding = dict(type="clarity", severity="major", location="ch-4.html#sec-4-1", description="Clarify 4.1")
    part(root, 1, "ch-4", findings=[finding])
    assert sync(root, "--merge-audit", "--mode", "scope", "--expect", "4")[0] == 0
    status = scan(root)["audit"]
    check("T5: scope identifies the only chapter reviewed and no cross pass",
          status["scope"] == ["4"] and status["mode"] == "scope" and not status["cross_checked"])
    move(root)
    assert build(root)[0] == 0
    for label in ("ch-1", "ch-2", "ch-4", "ch-5", "cross"):
        part(root, 2, label)
    assert sync(root, "--merge-audit", "--mode", "full")[0] == 0
    status = scan(root)["audit"]
    report = Path(root, ".book-state/audits/audit-2.json")
    item = json.loads(read(report))["findings"][0]
    check("T5: status distinguishes full inspection with cross pass",
          status["scope"] == "book" and status["mode"] == "full" and status["cross_checked"])
    check("T1: location and owner move together", item["part"] == "ch-5"
          and item["location"] == "ch-5.html#sec-5-1" and status["prior"]["parts"] == {"ch-5": ["F1"]})
    user_decision(root, "แก้ A2-B1 F1")
    assert sync(root, "--set-audit", "approved", "--audit", "2", "--confirm", "A2-B1", "--findings", "F1")[0] == 0
    for sid in ("4.2", "5.2"):
        path = Path(draft(root, sid[0]))
        original = path.read_bytes()
        insert(root, sid, "outside approval")
        bump_only(root, sid[0])
        check("T1: approved 5.1 excludes " + sid, "audit.stale" in codes(build(root)[1], "errors")
              and "outside approval" not in read(page(root, f"ch-{sid[0]}.html")))
        path.write_bytes(original)
    insert(root, "5.1", "inside approval")
    bump_only(root, "5")
    check("T1: approved 5.1 publishes", build(root)[0] == 0 and "inside approval" in read(page(root, "ch-5.html")))
    before = report.read_bytes()
    path = part(root, 2, "recheck", batch="A2-B1", results=[dict(id="F1", resolution="fixed")],
                sourceReads=[dict(file="sources/ch5/5 normal.md", loc=f"l.{i}") for i in range(1, 5)])
    check("T6: extra reads leave the active batch and part intact",
          "audit.budget" in codes(sync(root, "--merge-audit")[1]) and path.exists() and report.read_bytes() == before)
    check("T6: an evidence-only recheck closes the approved finding", recheck(root, 2, "fixed")[1]["audit"]["status"] == "applied")
    for loc in ("ch-5.html#sec-5-1", "ch-4.html#sec-5-1", "ch-4.html#sec-4-9", "ch-4.html#sec4-1"):
        part(root, 3, "ch-4", findings=[dict(finding, location=loc)])
        check("T1: refuse inconsistent finding " + loc, "audit.scope" in codes(sync(root, "--merge-audit")[1]))

    root = project("210-missing-part")
    assert build(root)[0] == 0
    part(root, 1, "cross")
    assert sync(root, "--merge-audit", "--mode", "scope", "--expect", "4", "cross")[0] == 0
    move(root)
    item = json.loads(read(Path(root, ".book-state/audits/audit-1.json")))["findings"][0]
    check("T1: a missing inspection follows its chapter", item["part"] == item["requires_part"] == "ch-5", item)

    root = project("210-old-rewrite")
    assert build(root)[0] == sync(root, "--plan", "--rewrite")[0] == 0
    ledger = Path(root, ".book-state/drafts/L2/inputs.json")
    data = json.loads(read(ledger))
    data["briefed"]["3"]["required"] = {}
    write(ledger, json.dumps(data))
    bump_only(root, "3")
    check("T3: resume older rewrite assignments without accepting a revision alone",
          "3" in scan(root)["level"]["write_full"] and sync(root, "--plan")[0] == 0
          and set(json.loads(read(ledger))["briefed"]["3"]["required"]) == {"3.1", "3.2", "3.3"})

    for case in ("T2", "T3", "T4"):
        root = project("210-" + case)
        touch_draft(root, "3")
        assert build(root)[0] == 0
        src = Path(root, "sources/ch3/3 probability.md")
        ext = "ch3/3-probability.md"
        labels = {1: "สุ่มหมายเลขบัตร", 5: "เลือกชมรม"}
        for n, label in labels.items():
            edit(src, f"- point {n} of", f"- point {n} {label} of")
        reextract(root, ext, [labels.get(i, i) for i in range(1, 13)])
        assert sync(root, "--stamp")[0] == 0
        assert sync(root, "--plan", *(["--rewrite"] if case == "T3" else []))[0] == 0
        insert(root, "3.1", labels[1])
        if case == "T2":
            move(root)
        elif case == "T3":
            for c in ("1", "2", "4"):
                touch_draft(root, c)
        cid = "4" if case == "T2" else "3"
        if case == "T4":
            insert(root, "3.2", labels[5])
        bump_only(root, cid)
        if case == "T4":
            status = scan(root)
            check("T4: resume flags changed content even without writing assignments",
                  status["render"]["required"] and status["render"]["review_chapters"] == ["3"]
                  and sync(root, "--plan")[1]["write"] == {} and build(root)[0] == 0 and not scan(root).get("render"))
        else:
            check(case + ": revision alone cannot complete untouched sections",
                  cid not in scan(root)["level"]["current"] and "draft.stale" in codes(build(root)[1], "errors"))
            assert sync(root, "--plan")[0] == 0
            insert(root, cid + ".2", labels[5])
            if case == "T3":
                edit(draft(root, cid), 'rev="2" -->', 'rev="2" -->\n<!-- book-kit:reviewed rev="2" sections="3.3" -->')
            check(case + ": preserve completed edits and accept the remaining work",
                  build(root)[0] == 0 and validate(root)[0] == 0
                  and all(t in read(page(root, f"ch-{cid}.html")) for t in labels.values()))

    root = project("210-year")
    assert build(root)[0] == 0
    src = Path(root, "sources/ch4/4 normal.md")
    for dest in ("course/2026/Unit 4/4 normal.md", "course/Unit 7/Section 7.2/7.3.1.md"):
        target = Path(root, "sources", dest)
        target.parent.mkdir(parents=True)
        src.rename(target)
        src = target
        status = scan(root)
        check("U1: preserve chapter on move to " + dest, "renumber" not in status["state"]
              and bool(status.get("numbering_conflicts")) == ("7.3" in dest)
              and sync(root, "--sources")[0] == sync(root, "--plan")[0] == 0 and scan(root)["chapters"][-1] == "4")

    root = project("210-evidence")
    assert build(root)[0] == sync(root, "--plan")[0] == 0
    ext = "ch2/2.2-dispersion.md"
    src = Path(root, "sources/ch2/2.2 dispersion.md")
    def units():
        return run("read_units.py", "--sections", "2.1", "2.2.1", root=root)
    def refused():
        result = units()
        return result.returncode == 2 and not result.stdout and "--plan" in result.stderr
    edit(extraction(root, ext), "- teaches: point 4", "- teaches: modified")
    check("U2: reject a modified extraction without releasing earlier results", refused())
    edit(extraction(root, ext), "- teaches: modified", "- teaches: point 4")
    write(src, read(src) + "- new unit\n")
    check("U2: reject a changed source before extraction", refused())
    reextract(root, ext, ["inserted", *range(1, 11)])
    assert sync(root, "--stamp")[0] == 0
    check("U2: reject old slice after stamp repoints unit numbers", refused())
    plan = load_plan(root)
    section(plan, "2.2")["covers"] = [f"ext:{ext}#U1-U3"]
    save_plan(root, plan)
    assert sync(root, "--plan")[0] == 0
    check("U2: refreshed slice returns exactly U4-U7", list(J(units())["2.2.1"]) == [f"ext:{ext}#U{i}" for i in range(4, 8)])

    root = project("210-answer", 1)
    edit(draft(root, "2", 1), '<a href="#sec-2-2-1">2.2.1</a>', '<a href="#sec-2-3"><em>2.2.1</em></a>')
    assert build(root)[0] == 0
    check("U3: recall label must agree with a valid destination", "level.recall_link" in codes(validate(root)[1], "warnings"))


def t_revised_212():
    """Regression checks for the four multi-subject readiness findings."""
    from pathlib import Path
    sys.path.insert(0, SCRIPTS)
    from validate_book import PageScan
    from sync_state import comparison_text, check_learning, check_reused_answers

    for level in (1, 2):
        root = project("invisible-body-" + str(level), level)
        assert build(root)[0] == 0
        original = read(page(root, "ch-1.html"))
        path = draft(root, 1, level)
        body, summary = read(path).split('<div class="callout summary">', 1)
        stamp, rest = body.split("\n", 1)
        write(path, stamp + '\n<div hidden>' + rest + '</div><div class="callout summary">' + summary)
        rc, result = rejected_candidate(root)
        check(f"visibility: hidden L{level} chapter rejected before replacing publication",
              "draft.section_empty" in codes(result) and original == read(page(root, "ch-1.html")), result)
    ps = PageScan()
    ps.feed('<main><h2 id="sec-1-1">1.1 Test</h2><div class="callout formula">'
            '<p class="where" hidden>hidden definitions</p></div><div style="display:none">'
            '<ol><li>hidden term</li></ol><figure>hidden diagram</figure><div class="callout example">'
            'hidden example</div></div><p>visible text</p></main>')
    ps.close()
    check("visibility: hidden examples, formulas, keywords and instructions cannot satisfy coverage",
          not ps.sec_has_ol and not ps.sec_examples and ps.formulas_bare == 1
          and "".join(ps.sec_text["1.1"]) == "visible text")

    root = project("goals-adoption")
    assert build(root)[0] == 0
    plan = load_plan(root)
    check("migration: list unclassified IDs without rewriting the old plan",
          "2.1" in scan(root)["unclassified_sections"] and "2.1" in validate(root)[1]["stats"]["unclassified_sections"])
    plan["chapters"][1]["sections"].append({"id":"2.4", "title_th":"new", "covers":[]})
    save_plan(root, plan)
    check("migration: a new section in an existing plan requires its own goals",
          "plan.learning_goals" in codes(sync(root, "--plan")[1]))
    plan["chapters"][1]["sections"].pop()
    section(plan, "2.1")["learning_goals"] = ["concept"]
    save_plan(root, plan)
    assert sync(root, "--plan")[0] == 0
    del section(plan, "2.1")["learning_goals"]
    save_plan(root, plan)
    check("migration: a classified ID cannot silently revert to an unclassified ID",
          "plan.learning_goals" in codes(sync(root, "--plan")[1]))
    for version in (5, 6):
        fresh = Path(TMP, f"new-plan-{version}")
        fresh.mkdir()
        assert run("init_project.py", root=str(fresh)).returncode == 0
        save_plan(fresh, dict(plan, planVersion=version))
        check(f"new project: version {version} cannot omit goal fields even before drafting",
              "plan.learning_goals" in codes(sync(fresh, "--plan")[1]))

    one = "The bridge was used on day eight"
    two = "Its construction date is unknown"
    prose = "".join((one + two).split())
    target = {"4.1": ("ch-4.html", prose, prose, ["history"], ["history"])}
    def evidence(answer, first=one, second=two):
        out = {"problems": []}
        record = {"source": first, "inference": second, "answer": answer}
        parts = {"ch-4": {"understanding": {"4.1": {"history": record}}}}
        checked = check_learning(target, parts, [], out)
        check_reused_answers(checked, {"understanding": {"6.1": {"visual": {"answer": "Compare the points"}}}}, out)
        return codes(out)
    for answer in (one + ".", one + ", " + two + "!", "Compare the points"):
        check("evidence: reject copied or misplaced answer " + answer, evidence(answer) == ["audit.understanding"])
    good = "It had to exist by the time people crossed it."
    check("evidence: shifted excerpts do not establish two independent facts",
          evidence(good, one[:-1], one[1:]) == ["audit.understanding"] and not evidence(good))
    check("evidence: preserve decimals, division and mathematical signs",
          all(comparison_text(a) != comparison_text(b) for a, b in
              [("1.23", "123"), ("a/b", "ab"), ("2+3", "2-3")]))
    for method in ("--plan", "--renumber"):
        for case, pairs in [("ambiguous", ["2.1=2.9", " 2.1 = 2.8 "]), ("unknown", ["2.99=2.9"])]:
            root = project("mapping-" + case + method)
            assert build(root)[0] == 0
            args = [method]
            if method == "--plan":
                save_plan(root, dict(load_plan(root), renumber_request=pairs))
            else:
                args += pairs
            def saved():
                return {p.relative_to(root): p.read_bytes() for p in Path(root, ".book-state").rglob("*") if p.is_file()}
            before = saved()
            rc, y = sync(root, *args)
            check(f"renumber: {method} rejects {case} mappings atomically",
                  rc == 1 and "renumber.map" in codes(y) and saved() == before, y)


def t_subject_goals():
    """Subject-specific goals and safe state transitions on existing projects."""
    from pathlib import Path
    sys.path.insert(0, SCRIPTS)
    from validate_book import PageScan

    def parse(text):
        scan_page = PageScan()
        scan_page.feed('<main><h2 id="sec-1-1">1.1 Example</h2>' + text + '</main>')
        scan_page.close()
        return scan_page.sec_programs, "".join(q for q, _ in scan_page.sec_prose.get("1.1", []))

    for hidden in ('hidden', 'style="DISPLAY : none !important"', 'style="visibility: collapse"',
                   'style="opacity:0.0"', 'aria-hidden="true"', 'style="content-visibility:hidden"'):
        _, text = parse(f'<div {hidden}><div>omitted</div>alsohidden</div><p>visible</p>')
        check("subject: skip nested hidden evidence and resume after " + hidden, text.strip("\0") == "visible")
    programs, text = parse('<pre>verse</pre><figure><figcaption>caption</figcaption></figure>'
                           '<pre class="mermaid"><code>graph</code></pre><p>reading</p>')
    check("subject: poems, diagrams and figure captions cannot provide a code trace",
          not programs and text.strip("\0") == "reading")
    check("subject: both semantic code block conventions trigger review",
          all(parse(markup)[0] == {"1.1"} for markup in
              ('<pre><code>calculate()</code></pre>', '<pre class="language-python">calculate()</pre>')))
    root = project("subject-delta")
    assert build(root)[0] == 0
    plan = load_plan(root)
    for bad in ([], ["unknown"], ["concept", 2]):
        section(plan, "2.1")["learning_goals"] = bad
        save_plan(root, plan)
        check("subject: malformed goals rejected " + str(bad), sync(root, "--plan")[0] == 1)
    section(plan, "2.1")["learning_goals"] = ["concept", "calculation"]
    save_plan(root, plan)
    rc, y = sync(root, "--plan")
    brief = Path(root, ".book-state/plan/slices/ch-2.json")
    check("subject: changing goals affects only the assigned section and reaches the writer",
          rc == 0 and list(y["write"]) == ["2"] and y["write"]["2"]["changed"] == ["2.1"]
          and json.loads(read(brief))["learning_goals"] == {"2.1": ["calculation", "concept"]}, y)
    root = project("subject-move")
    plan = load_plan(root)
    section(plan, "2.1")["prerequisites"] = ["1"]
    save_plan(root, plan)
    assert build(root)[0] == 0
    def saved():
        return {p.relative_to(root): p.read_bytes() for p in Path(root, ".book-state").rglob("*") if p.is_file()}
    before = saved()
    rc, y = sync(root, "--renumber", "1=9")
    check("subject: an invalid prerequisite move cannot mutate any live planning files",
          rc == 1 and "plan.prerequisite" in codes(y) and before == saved(), y)


def t_212():
    """Separate coverage and working code from a beginner's explanation of that code."""
    from pathlib import Path
    program = ("class Button:\n"
               "    def press(self):\n"
               "        if self.enabled:\n"
               "            self.on_press(self.value)\n\n"
               "class Save(Button):\n"
               "    enabled = True\n"
               "    value = 7\n"
               "    def on_press(self, value):\n"
               "        print(value)\n\n"
               "Save().press()")
    flow = "ปุ่มบันทึกสืบทอดเมธอดกดปุ่มมาจากคลาสแม่"
    change = "ถ้าปิดปุ่มไว้เงื่อนไขจะไม่ผ่าน จึงไม่มีตัวเลขปรากฏ"
    explanation = (f"<p>{flow} เมื่อกดปุ่ม เมธอดนี้ตรวจว่าปุ่มเปิดอยู่หรือไม่ "
                   "ถ้าเปิดอยู่จะส่งค่า 7 ที่เก็บในปุ่มให้ฟังก์ชันรับเหตุการณ์ของปุ่มบันทึกพิมพ์ออกมา</p>"
                   f"<p>{change} ถ้ากดแล้วเงียบ ให้ตรวจค่าที่เปิดปิดปุ่มก่อน</p>")
    proof = {"1": {"flow": flow, "change": change}}
    check("L2: runnable example prints 7 and its disabled variation prints nothing",
          all(subprocess.check_output([sys.executable, "-c", program.replace("= True", "= " + flag)]).strip() == result
              for flag, result in (("True", b"7"), ("False", b""))))

    def lesson(name, level=2, prose=""):
        root = project(name, level)
        src = Path(root, "sources/ch1/1 intro.md")
        note = Path(extraction(root, "ch1/1-intro.md"))
        write(src, program + "\n")
        write(note, '---\nsource: sources/ch1/1 intro.md\nchapter: "1"\n---\n\n# Units\n\n'
              f'## U1 [l.1-{len(program.splitlines())}] (critical) Button callback\n'
              '- teaches: Save extends Button. Calling press prints 7 when enabled.\n- keys: Button; Save\n')
        plan = load_plan(root)
        section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1"]
        save_plan(root, plan)
        write(draft(root, 1, level), f'<!-- book-kit:draft chapter="1" level="{level}" rev="1" -->\n'
              f'<pre><code>{program}</code></pre>{prose}<div class="callout summary"><p>{change}</p></div>')
        assert sync(root, "--stamp")[0] == 0
        assert build(root)[0] == 0
        return root

    def inspect(root, cid, evidence=None, issues=None, level=2):
        status = scan(root)
        n = status["audit"].get("latest", 0) + 1
        part = Path(root, f".book-state/audits/audit-{n}.part-ch-{cid}.json")
        write(part, json.dumps(dict(snapshot=status["audit_snapshot"], level=level, mode="chapter",
                                    chapter=cid, mechanisms=evidence or {}, findings=issues or [])))
        return sync(root, "--merge-audit", "--audit", str(n), "--mode", "scope", "--expect", cid)

    root = lesson("mechanism-code")
    rc, report = validate(root)
    check("L2: complete units, required terms and executable code still expose missing prose",
          rc == 0 and "content.key_missing" not in codes(report, "warnings")
          and "level.mechanism_missing" in codes(report, "warnings")
          and report["stats"]["mechanism_sections"]["1"] == ["1"], report)
    rc, result = inspect(root, "1")
    check("L2: an empty inspection cannot certify code-only teaching",
          rc == 1 and "audit.mechanism" in codes(result) and "ch-1.html#sec-1" in result["problems"][0]["detail"]
          and Path(root, ".book-state/audits/audit-1.part-ch-1.json").exists(), result)
    spoof = {"1": {"flow": "self.on_press(self.value)", "change": change}}
    check("L2: code and chapter summary cannot supply audit excerpts",
          "audit.mechanism" in codes(inspect(root, "1", spoof)[1]))
    gap = dict(type="mechanism", severity="major", location="ch-1.html#sec-1",
               description="The reader must guess which method calls on_press and where 7 comes from.",
               suggested_fix="Trace the inherited press method, value and disabled case.")
    rc, result = inspect(root, "1", issues=[gap])
    check("L2: a specific explanation gap is reportable and waits for approval",
          rc == 0 and result["audit"]["status"] == "pending_approval"
          and "mechanism" in result["audit"]["findings"][0], result)
    user_decision(root, "apply-fixes A1-B1 F1")
    assert sync(root, "--set-audit", "approved", "--confirm", "A1-B1")[0] == 0
    check("L2: an unsupported fixed verdict cannot close a mechanism finding",
          "audit.mechanism" in codes(recheck(root, 1, "fixed")[1]) and scan(root)["audit"]["status"] == "approved")
    edit(draft(root, 1), "</pre>", "</pre>" + explanation)
    assert build(root)[0] == 0
    recheck_path = Path(root, ".book-state/audits/audit-1.part-recheck.json")
    part = json.loads(read(recheck_path))
    part.update(snapshot=scan(root)["audit_snapshot"], mechanisms=proof)
    write(recheck_path, json.dumps(part))
    rc, result = sync(root, "--merge-audit", "--audit", "1")
    check("L2: recheck accepts the two explanations in the corrected section",
          rc == 0 and result["audit"]["status"] == "applied", result)

    root = lesson("mechanism-explained", prose=explanation)
    # Simulate upgrading an already published book with no pending writer work.
    publication = Path(root, ".book-state/publication.json")
    metadata = json.loads(read(publication))
    metadata["L2"].pop("mechanism_sections")
    metadata["L2"]["pending"] = []
    write(publication, json.dumps(metadata))
    check("L2: upgrade schedules a first inspection of existing code without rewriting",
          build(root)[0] == 0 and scan(root)["audit"].get("review_chapters") == ["1", "3"]
          and not scan(root)["level"]["write_delta"])
    check("L2: repeating the flow as a changed condition fails",
          "audit.mechanism" in codes(inspect(root, "1", {"1": dict(flow=flow, change=flow)})[1]))
    check("L2: an explanation outside this section does not count",
          "audit.mechanism" in codes(inspect(root, "1", {"1": dict(flow=flow, change="a made up passage")})[1]))
    rc, result = inspect(root, "1", proof)
    check("L2: a scoped inspection retains grounded evidence and clears just that chapter",
          rc == 0 and result["audit"]["status"] == "clean" and build(root)[0] == 0
          and scan(root)["audit"]["review_chapters"] == ["3"]
          and json.loads(read(Path(root, ".book-state/audits/audit-1.json")))["mechanisms"] == proof, result)
    root = lesson("mechanism-inline", prose=(
        '<p>ปุ่ม <code>Save</code> เรียกเมธอดกดปุ่มที่รับมาจากคลาสแม่</p>'
        '<p hidden>hidden variant must not count</p><p><code>self.on_press(self.value)</code></p>'
        f'<p>{change}</p>'))
    evidence = {"1": {"flow": "ปุ่ม Save เรียกเมธอดกดปุ่ม", "change": "hidden variant must not count"}}
    check("L2: hidden text does not count as a variation",
          "audit.mechanism" in codes(inspect(root, "1", evidence)[1]))
    check("L2: inline code alone is not a causal explanation",
          "audit.mechanism" in codes(inspect(root, "1", spoof)[1]))
    evidence["1"]["change"] = change
    check("L2: Thai prose spanning an inline identifier is citeable", inspect(root, "1", evidence)[0] == 0)
    root = lesson("mechanism-replacement", prose=explanation)
    path = Path(root, ".book-state/audits")
    write(path / "audit-1.part-cross.json", json.dumps(dict(mode="cross", level=2, findings=[])))
    assert sync(root, "--merge-audit", "--mode", "scope", "--expect", "1", "cross")[0] == 0
    user_decision(root, "apply-fixes A1-B1 F1")
    assert sync(root, "--set-audit", "approved", "--confirm", "A1-B1")[0] == 0
    replacement = dict(mode="chapter", chapter="1", batch="A1-B1", level=2,
                       snapshot=scan(root)["audit_snapshot"], findings=[])
    batch = dict(mode="recheck", batch="A1-B1", level=2, snapshot=replacement["snapshot"],
                 results=[{"id": "F1", "resolution": "fixed"}], findings=[], replacementParts={"ch-1": replacement})
    write(path / "audit-1.part-recheck.json", json.dumps(batch))
    check("L2: a replacement inspection also needs mechanism evidence",
          "audit.mechanism" in codes(sync(root, "--merge-audit")[1]))
    replacement["mechanisms"] = proof
    write(path / "audit-1.part-recheck.json", json.dumps(batch))
    check("L2: grounded replacement closes the missing inspection",
          sync(root, "--merge-audit")[1].get("audit", {}).get("status") == "applied")
    root = lesson("mechanism-review", 1)
    check("L1: no Level 2 evidence requirement", not validate(root)[1]["stats"].get("mechanism_sections")
          and inspect(root, "1", level=1)[0] == 0)

    root = project("mechanism-notes")
    edit(extraction(root, "ch2/2.3-review.md"), "- visual: none",
         "- visual: none\n- flags: mechanism\n- learning-gap: The slide assumes a known divisor.")
    plan = load_plan(root)
    section(plan, "2.1")["prerequisites"] = ["1"]
    section(plan, "2.2")["mechanism"] = True
    save_plan(root, plan)
    assert build(root)[0] == 0
    brief = json.loads(read(Path(root, ".book-state/plan/slices/ch-2.json")))
    row = next(u for u in brief["units"]["2.1"] if u["state"] == "merged")
    check("L2: merged notes keep the gap, locator and owner in the writer's brief",
          row.get("mechanism") and row["at"] == "§1" and row["learning_gaps"] == ["The slide assumes a known divisor."]
          and brief.get("mechanism_sections") == ["2.1", "2.2"], row)
    check("L2: the planner and analyst can identify mechanisms without code",
          validate(root)[1]["stats"]["mechanism_sections"]["2"] == ["2.1", "2.2"])
    rc, result = inspect(root, "2")
    check("L2: empty evidence fails independently in each assigned section",
          rc == 1 and codes(result) == ["audit.mechanism", "audit.mechanism"]
          and [x["detail"].split(":")[0] for x in result["problems"]] == ["ch-2.html#sec-2-1", "ch-2.html#sec-2-2"])
    Path(root, ".book-state/audits/audit-1.part-ch-2.json").rename(Path(root, "saved-test-part.json"))
    check("L2: a scoped audit of another chapter needs no unrelated proof", inspect(root, "4")[0] == 0)
    edit(draft(root, 2), '2.2.1 พิสัยและควอร์ไทล์</h3>', '2.2.1 พิสัยและควอร์ไทล์</h3>' + explanation)
    assert build(root)[0] == 0
    rc, result = inspect(root, "2", {"2.2": proof["1"], "2.1": proof["1"]})
    check("L2: a child explanation cannot certify its parent or a sibling",
          rc == 1 and codes(result) == ["audit.mechanism", "audit.mechanism"])
    for dependency in ("2.1", "3.1", "9.9"):
        section(plan, "2.1")["prerequisites"] = [dependency]
        save_plan(root, plan)
        check("planning: reject unavailable prerequisite " + dependency,
              "plan.prerequisite" in codes(sync(root, "--plan")[1]))
    section(plan, "2.1")["prerequisites"] = ["1"]
    section(plan, "4.1")["prerequisites"] = ["3.2"]
    plan["renumber_request"] = ["3.2=3.3", "3.3=3.2"]
    save_plan(root, plan)
    rc, result = sync(root, "--plan")
    check("planning: prerequisite follows the original concept after a move",
          rc == 0 and section(load_plan(root), "4.1")["prerequisites"] == ["3.3"], result)


def t_211():
    """Both editions teach every assigned unit in its own section."""
    from pathlib import Path
    for level in (1, 2):
        root = project(f"211-coverage-{level}", level)
        path = draft(root, "2", level)
        edit(path, "(median)", "(med.)")
        edit(path, "(mode)", "(model)")
        edit(path, '<div class="callout summary">', '<div class="callout summary"><p>median</p>')
        edit(path, '<h3 id="sec-2-2-1">', '<ol><li> </li></ol><h3 id="sec-2-2-1">')
        edit(draft(root, "4", level), '<p class="where">', '<p class="where"> </p><p>')
        edit(path, ' data-supplement="S-2.2.2.1-a"', '')
        edit(path, '<div class="callout summary">', '<div class="callout summary" data-supplement="S-2.2.2.1-a">')
        edit(extraction(root, "ch2/2.2-dispersion.md"), "- visual: none", "- visual: none\n- flags: procedure")
        edit(extraction(root, "ch2/2.3-review.md"), "- visual: none", "- visual: none\n- flags: abstract | procedure")
        rc, result = build(root)
        check(f"2.1.1 L{level}: evidence warnings leave publication and review separate", rc == 0, result)
        rc, report = validate(root)
        warnings = {w["code"]: w["detail"] for w in report["warnings"]}
        keys = warnings.get("content.key_missing", "")
        check(f"2.1.1 L{level}: summary-only keys and substrings cannot mask missing section terms",
              rc == 0 and "'median'" in keys and "'mode'" in keys and "section 2.1" in keys, warnings)
        steps = warnings.get("level.steps_missing", "")
        check(f"2.1.1 L{level}: empty lists and child procedures cannot stand in for parent or merged steps",
              "section 2.2)" in steps and "section 2.1)" in steps and "section 2.2.1)" not in steps, warnings)
        check(f"2.1.1 L{level}: empty symbol definitions and supplements in the summary need review",
              "formula.where_missing" in warnings and "supplement.misplaced" in warnings, warnings)
        brief = json.loads(read(Path(root, ".book-state/plan/slices/ch-2.json")))
        merged = [u for u in brief["units"]["2.1"] if u["state"] == "merged"]
        check(f"2.1.1 L{level}: the brief keeps merged teaching flags",
              len(merged) == 1 and merged[0].get("abstract") and merged[0].get("procedure"), merged)

    root = project("211-omissions")
    plan = load_plan(root)
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1"]
    reasons = ["skip for level 2", "เกินระดับ 2 สำหรับผู้เริ่มต้น", "ประหยัดโทเคน", "L2 only",
               "same example as U1 at level 20"]
    plan["omitted"] = [{"ref": f"ext:ch1/1-intro.md#U{n}", "state": "omitted_justified", "reason": reason}
                       for n, reason in enumerate(reasons, 2)]
    save_plan(root, plan)
    build(root)
    rc, report = validate(root)
    flagged = [w["detail"].split(": ")[0] for w in report["warnings"] if w["code"] == "coverage.brevity_reason"]
    check("2.1.1: neither beginner status nor token savings justify cutting coverage",
          rc == 0 and flagged == [f"ext:ch1/1-intro.md#U{n}" for n in range(2, 6)], flagged)

    root = project("211-merged")
    plan = load_plan(root)
    s = section(plan, "2.1")
    s["merged"] += s["covers"]
    s["covers"] = []
    save_plan(root, plan)
    path = draft(root, "2")
    write(path, re.sub(r'(<h2 id="sec-2-1">.*?</h2>).*?(?=<h2 id="sec-2-2">)', r'\1\n', read(path), flags=re.S))
    rc, result = rejected_candidate(root)
    check("2.1.1: even merged-only evidence needs a real explanation", "draft.section_empty" in codes(result), result)


def t_211_readiness():
    """Reproduce the deployment review against actual project folders."""
    from pathlib import Path

    def inspect(root, number, issues=None):
        status = scan(root)
        for label in [*status["chapters"], "cross"]:
            part = "cross" if label == "cross" else f"ch-{label}"
            data = dict(mode="cross" if label == "cross" else "chapter", level=status["config"]["level"],
                        snapshot=status["audit_snapshot"], findings=(issues or {}).get(label, []))
            if label != "cross":
                data["chapter"] = label
            save = Path(root, f".book-state/audits/audit-{number}.part-{part}.json")
            write(save, json.dumps(data))
        return sync(root, "--merge-audit", "--mode", "full", "--audit", str(number))

    def finding(location):
        return dict(type="clarity", severity="major", location=location, description="Verify the example")

    for level in (1, 2):
        root = project(f"resume-damage-{level}", level)
        assert build(root)[0] == 0 and inspect(root, 1)[0] == 0
        edit(draft(root, "4", level), "</p>", " updated</p>")
        for name in ("index.html", "ch-4.html"):
            path = Path(page(root, name))
            original = path.read_bytes()
            path.unlink()
            status = scan(root)
            check(f"recovery L{level}: missing {name} preserves changed chapter scope",
                  status["render"].get("review_chapters") == ["4"] and status["render"]["required"], status)
            if name == "index.html":
                path.write_bytes(original)
        assert sync(root, "--plan")[1]["write"] == {}
        assert build(root)[0] == 0 and validate(root)[0] == 0
        check(f"recovery L{level}: unfinished review survives rebuild and resume",
              " updated</p>" in read(path) and build(root)[0] == 0 and scan(root)["audit"].get("review_chapters") == ["4"])
        check(f"recovery L{level}: inspecting the new publication clears the pending review",
              inspect(root, 2)[0] == 0 and not scan(root)["audit"].get("review_chapters"))

    root = project("unverifiable-status")
    assert build(root)[0] == 0 and inspect(root, 1)[0] == 0
    for name in (".book-state/plan/book-plan.json", "book.config.json"):
        path = Path(root, name)
        original = path.read_bytes()
        write(path, "{")
        result = scan(root)
        audit = result["audit"]
        check("recovery: unreadable " + name + " cannot display a current clean verdict",
              "audit_snapshot" not in result and audit.get("snapshot_error") and audit.get("stale")
              and audit["status"] == "stale" and audit.get("previous_status") == "clean"
              and (result.get("plan_error") or result["config"].get("issues"))
              and sync(root, "--plan")[0] == 1, result)
        path.write_bytes(original)
    check("recovery: restoring original inputs restores the matching verdict", scan(root)["audit"]["status"] == "clean")
    assert inspect(root, 2, {"4": [finding("ch-4.html#sec-4-1")]})[0] == 0
    Path(plan_path(root)).unlink()
    audit = scan(root)["audit"]
    check("recovery: a missing plan with open findings disables approval",
          audit.get("stale") and audit["open"] == 1 and "reference" not in audit["approval"], audit)

    root = project("reader-key")
    other = project("reader-key-other")
    assert build(root)[0] == 0 and build(other)[0] == 0
    slug = book_data(root)["slug"]
    check("reader: identical titles use separate keys", slug != book_data(other)["slug"])
    set_config(root, title="Revised title")
    Path(page(root, "assets/book-data.js")).unlink()
    check("reader: title change and metadata recovery retain progress",
          build(root)[0] == 0 and book_data(root)["slug"] == slug)
    set_config(root, slug="personal-book")
    check("reader: explicit slug remains supported", build(root)[0] == 0 and book_data(root)["slug"] == "personal-book")

    root = project("ready-unreadable")
    src = "sources/ch5/5 broken.pdf"
    write(Path(root, src), "not a readable PDF")
    note = Path(root, scan(root)["extract"][0]["extraction"])
    write(note, f'---\nsource: {src}\nchapter: "5"\n---\n\n# Error\nUnreadable PDF\n')
    assert sync(root, "--stamp")[0] == 0 and sync(root, "--plan")[0] == 0
    assert build(root)[0] == 0
    rc, result = inspect(root, 1)
    audits = Path(root, ".book-state/audits")
    check("readiness: an unreadable source outside all slices blocks a clean audit and preserves parts",
          rc == 1 and "audit.incomplete" in codes(result) and not (audits / "audit-1.json").exists()
          and (audits / "audit-1.part-cross.json").exists()
          and scan(root)["audit"]["incomplete_sources"] == [src], result)
    write(audits / "audit-1.json", json.dumps(dict(id="A1", level=2, status="clean", findings=[],
                                                 snapshot=scan(root)["audit_snapshot"])))
    check("readiness: older clean verdicts cannot conceal an extraction error",
          scan(root)["audit"]["status"] == "incomplete")
    Path(root, src).unlink()
    assert sync(root, "--sources")[0] == 0 and sync(root, "--plan")[0] == 0 and build(root)[0] == 0
    check("readiness: a fresh inspection can pass after the error is resolved",
          inspect(root, 2)[1]["audit"]["status"] == "clean")

    root = project("ready-recheck")
    issue = dict(finding("ch-2.html#sec-2-1"), type="extraction", source="sources/ch2/2.1 central.md l.1")
    assert build(root)[0] == 0 and inspect(root, 1, {"2": [issue]})[0] == 0
    user_decision(root, "apply-fixes A1-B1 F1")
    assert sync(root, "--set-audit", "approved", "--confirm", "A1-B1")[0] == 0
    note = Path(extraction(root, "ch2/2.1-central.md"))
    write(note, read(note) + "\n# Error\nUnreadable fragment\n")
    rc, result = recheck(root, 1, "fixed")
    check("readiness: a recheck cannot close a finding with incomplete evidence",
          rc == 1 and "audit.incomplete" in codes(result) and scan(root)["audit"]["status"] == "approved", result)

    root = project("ready-names")
    for i, name in enumerate(("Notes.md", "notes.md"), 1):
        write(Path(root, f"sources/Unit 2/Section 2.{i}/{name}"), f"lesson {i}")
    rows = scan(root)["extract"]
    check("readiness: concurrent assignments use distinct paths even on case-insensitive disks",
          len(rows) == 2 and len({r["extraction"].casefold() for r in rows}) == 2, rows)
    for row in rows:
        write(Path(root, row["extraction"]), f'---\nsource: {row["path"]}\nchapter: "2"\n---\n'
              f'\n## U1 [l.1] (important) lesson\n- teaches: {row["section_hint"]}\n')
    assert sync(root, "--stamp")[0] == 0
    write(Path(root, "sources/Unit 2/Section 2.3/NOTES.md"), "third lesson")
    more = scan(root)["extract"]
    check("readiness: existing extraction names remain reserved on an incremental scan",
          len(more) == 1 and len({r["extraction"].casefold() for r in rows + more}) == 3
          and all(r["path"] in read(Path(root, r["extraction"])) for r in rows), more)

    root = project("ready-damage")
    assert build(root)[0] == 0
    for name in ("ch-2.html", "assets/style.css", "assets/fonts/text-thai-400.woff2", "index.html"):
        Path(page(root, name)).unlink()
        status = scan(root)
        check("readiness: missing output prompts a render without prose edits: " + name,
              status.get("render", {}).get("required") and not status["level"]["write_full"]
              and not status["level"]["write_delta"] and build(root)[0] == 0 and not scan(root).get("render"), status)
    edit(page(root, "ch-2.html"), "</main>", "changed</main>")
    check("readiness: the scan also detects a modified published page",
          scan(root).get("render", {}).get("files") == ["ch-2.html"])

    root = project("ready-retire")
    assert build(root)[0] == 0
    old = Path(root, ".book-state/audits/audit-1.json")
    assert inspect(root, 1, {"4": [finding("ch-4.html#sec-4-1")],
                             "cross": [finding("ch-3.html#sec-3-1 and ch-4.html#sec-4-2")]})[0] == 0
    Path(root, "sources/ch4/4 normal.md").unlink()
    assert sync(root, "--sources")[0] == 0
    plan = load_plan(root)
    plan["chapters"].pop()
    plan["removed"] = ["4.1", "4.2"]
    save_plan(root, plan)
    rc, synced = sync(root, "--plan")
    previous = json.loads(read(old))
    check("readiness: deleted targets stay in history without being marked fixed",
          rc == 0 and len(synced.get("removed_audit_targets", {}).get("A1", [])) == 2
          and any(f["location"] == "ch-4.html#sec-4-1" and f["resolution"] == "target_removed"
                  for f in previous["findings"]), previous)
    assert build(root)[0] == 0
    rc, result = inspect(root, 2)
    check("readiness: re-audit carries only the surviving cross-book target",
          rc == 0 and result["audit"]["carried"] == 1
          and json.loads(read(old.with_name("audit-2.json")))["findings"][0]["location"] == "ch-3.html#sec-3-1", result)

    root = project("ready-section")
    assert build(root)[0] == 0 and inspect(root, 1, {"4": [finding("ch-4.html#sec-4-1")]})[0] == 0
    copy_drafts(root, 1)
    original = Path(plan_path(root)).read_bytes()
    plan = load_plan(root)
    s = section(plan, "4.1")
    plan["chapters"][-1]["sections"].remove(s)
    plan["removed"] = ["4.1"]
    plan["renumber_request"] = ["4.2=4.1"]
    save_plan(root, plan)
    def state_files():
        return {p: p.read_bytes() for p in Path(root, ".book-state").rglob("*") if p.is_file()}
    before = state_files()
    rc, result = sync(root, "--plan")
    check("recovery: rejected renumber keeps both levels, plan, ledgers and audit byte-for-byte",
          rc == 1 and "coverage.gap" in codes(result) and result.get("renumber_cancelled")
          and not result.get("write") and state_files() == before, result)
    Path(plan_path(root)).write_bytes(original)
    check("recovery: reverting a rejected edit keeps the original audit actionable",
          scan(root)["audit"]["status"] == "pending_approval" and build(root)[0] == 0)
    section(plan, "4.2")["covers"] += s["covers"]
    save_plan(root, plan)
    rc, result = sync(root, "--plan")
    assignment = result.get("write", {}).get("4", {})
    check("recovery: number reuse gives the writer distinct update and deletion targets",
          rc == 0 and assignment.get("removed") == ["4.3"] and assignment.get("changed") == ["4.1"]
          and all(read(draft(root, 4, lv)).count('id="sec-4-1"') == 1
                  and read(draft(root, 4, lv)).count('id="sec-4-3"') == 1 for lv in (1, 2)), result)
    status = scan(root)["audit"]
    check("readiness: a reused section number never inherits its predecessor's finding or approval",
          rc == 0 and status["status"] == "retired" and status["open"] == 0 and "approval" not in status, result)
    # Simulate the writer merging both regions under the surviving heading.
    path = draft(root, 4)
    text = read(path)
    heading = re.search(r'<h2 id="sec-4-1">.*?</h2>', text)[0]
    write(path, re.sub(r'<h2 id="sec-4-3">.*?</h2>', heading, text.replace(heading, "")))
    touch_draft(root, 4)
    check("recovery: completed merge publishes without duplicate anchors",
          build(root)[0] == 0 and validate(root)[0] == 0 and read(page(root, "ch-4.html")).count('id="sec-4-1"') == 1)
    set_config(root, level=1)
    check("recovery: the second level also keeps a separate deletion target",
          sync(root, "--plan")[1].get("write", {}).get("4", {}).get("removed") == ["4.3"])

    root = project("ready-active")
    assert build(root)[0] == 0 and inspect(root, 1, {"4": [finding("ch-4.html#sec-4-1")]})[0] == 0
    user_decision(root, "apply-fixes A1-B1 F1")
    assert sync(root, "--set-audit", "approved", "--confirm", "A1-B1")[0] == 0
    old = Path(root, ".book-state/audits/audit-1.json")
    before = old.read_bytes()
    plan = load_plan(root)
    section(plan, "4.2")["covers"] += section(plan, "4.1")["covers"]
    plan["chapters"][-1]["sections"].pop(0)
    save_plan(root, plan)
    rc, result = sync(root, "--plan")
    check("readiness: deleting the target of an active batch cannot transfer the approval",
          rc == 1 and "audit.stale" in codes(result) and old.read_bytes() == before, result)

    root = project("ready-reasons")
    plan = load_plan(root)
    section(plan, "1")["covers"] = ["ext:ch1/1-intro.md#U1"]
    reasons = ["ยากเกินไปสำหรับผู้เริ่มต้น", "ตัดเพราะเป็นระดับที่ 2", "ซ้ำกับตัวอย่าง L2 regularization ในหัวข้อ 3.1",
               "ซ้ำกับตัวอย่างเรื่องแคชระดับ 2 ในหัวข้อ 3.1", "Too advanced for beginners"]
    plan["omitted"] = [dict(ref=f"ext:ch1/1-intro.md#U{n}", state="omitted_justified",
                            reason_code="covered_elsewhere", reason=r) for n, r in enumerate(reasons, 2)]
    save_plan(root, plan)
    rc, result = sync(root, "--plan")
    flagged = [w["detail"].split(": ")[0] for w in result["warnings"] if w["code"] == "coverage.brevity_reason"]
    check("readiness: level-based cuts are flagged without confusing technical terms with editions",
          rc == 0 and flagged == [f"ext:ch1/1-intro.md#U{n}" for n in (2, 3, 6)]
          and json.loads(read(coverage_path(root)))["ext:ch1/1-intro.md#U4"]["reason_code"] == "covered_elsewhere", result)
    plan["omitted"][0]["reason_code"] = "too_difficult"
    save_plan(root, plan)
    check("readiness: an invalid omission category blocks the plan",
          "coverage.reason_code" in codes(sync(root, "--plan")[1]))
    plan["planVersion"] = 5
    del plan["omitted"][0]["reason_code"]
    save_plan(root, plan)
    check("readiness: new plans require an explicit category for each justified omission",
          "coverage.reason_code" in codes(sync(root, "--plan")[1]))
    plan["omitted"][0].update(reason_code="out_of_scope", reason="Unrelated workshop announcement")
    save_plan(root, plan)
    check("readiness: the two semantic categories work together in a new plan",
          sync(root, "--plan")[0] == 0 and build(root)[0] == 0)


def main():
    t_212()
    t_211_readiness()
    t_211()
    t_210_review()
    t_210()
    t_guards()
    t_init()
    t_build_level2()
    t_level_store()
    t_freshness_and_supplements()
    t_level1_form()
    t_config()
    t_structure_changes()
    t_template_override()
    t_coverage()
    t_integrity()
    t_pdf_and_paths()
    t_structure()
    t_stale()
    t_scan_lifecycle()
    t_renumber()
    t_fuzz()
    t_office()
    t_evidence()
    t_audit_merge()
    t_v112()
    t_v113()
    t_v114()
    t_v115()
    t_v116()
    t_review_fixes()
    t_round_two()
    t_round_three()
    t_static_contract()
    t_subject_goals()
    t_revised_212()
    if "--browser" in sys.argv:
        fresh = project("browser")
        build(fresh)
        ren = project("browser-renumbered")
        build(ren)
        sync(ren, "--renumber", "3=4", "4=5")
        build(ren)
        t_browser(fresh, ren)
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed" + (f"; FAILED: {failed}" if failed else ""))
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
