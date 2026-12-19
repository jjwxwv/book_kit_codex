"""Book Kit 1.3.0 recheck against the 1.2.0 audit. Run from the unpacked ZIP's root, optional --browser."""
import json
import os
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path("tests").resolve()))
import run_tests as t

out = {}
def project(name):
    root = t.project(name)
    assert t.sync(root,"--plan")[0] == 0
    assert t.build(root)[0] == t.validate(root)[0] == 0
    return root

def status(root):
    rc, result = t.validate(root)
    return {"exit":rc, "problems":sorted(set(t.codes(result))), "warnings":sorted(set(t.codes(result, "warnings")))}

def submit(root, labels, mode="full", expect=(), findings=None, tag=None):
    a = t.scan(root)["audit"]
    tag = tag or a["review_id"]
    assert tag
    d = Path(root, ".book-state/audits")
    for label in labels:
        data = dict(review_id=tag,findings=(findings or {}).get(label, []))
        (d/f"audit-{a['next']}.part-{label}.json").write_text(json.dumps(data), encoding="utf-8")
    args = ["--merge-audit","--mode",mode]
    if expect:
        args += ["--expect", *expect]
    rc, z = t.sync(root,*args)
    z.get("audit",{}).pop("confirmation",None)
    return {"exit":rc, "codes":t.codes(z), "audit": z.get("audit")}

def run():
    root = project("failed-stamp")
    rel = "ch2/2.1-central.md"
    ext = Path(t.extraction(root,rel))
    original = ext.read_bytes()
    src = Path(root,"sources/ch2/2.1 central.md")
    plan = Path(t.plan_path(root))
    base = plan.read_bytes()
    before = t.covers(root,"2.1")
    src.write_bytes(src.read_bytes()+b"\n")
    t.reextract(root,rel,[1,2,3,4])
    text = t.read(ext)
    text = re.sub(r"## U4 \[l\.6-\d+\]", "## U4 [l.6]",text)
    t.write(ext,text)
    rc1, z1 = t.sync(root,"--stamp")
    after = t.covers(root,"2.1")
    changed = base != plan.read_bytes()
    ext.write_bytes(original)
    t.reextract(root,rel,[1,2,3,4,5])
    rc2, z2 = t.sync(root,"--stamp")
    rc3, z3 = t.sync(root,"--plan")
    out["failed_stamp"] = dict(before=before, rejected=rc1, problems=t.codes(z1), plan_changed=changed,
                                after_failure=after,restamp=rc2,after_correction=t.covers(root,"2.1"),
                                plan_exit=rc3,remaining=t.codes(z3),replan=t.scan(root).get("replan"))

    root = project("locators")
    source = "sources/ch4/4.4 ข้อจำกัด.md"
    t.write(Path(root,source),"ตัวอย่าง\nข้อยกเว้น\nสรุป\n")
    rel = t.scan(root)["extract"][0]["extraction"].split("extractions/")[1]
    t.line_extraction(root,rel,source,["l.0-999","s.8"])
    rc,z = t.sync(root,"--stamp")
    out["lines"] = dict(lines=3, spans=["l.0-999","s.8"],stamp=rc,problems=t.codes(z),
                        warnings=t.codes(z,"warnings"),queue=len(t.scan(root)["extract"]))

    root = project("scope")
    out["scope_without_expect"] = submit(root,["cross"],"scope")
    out["scope_without_expect"]["report_created"] = Path(root,".book-state/audits/audit-1.json").exists()
    out["scope_with_expect"] = submit(root,["cross"],"scope",["2","cross"])
    out["scope_with_expect"]["approval_exit"] = t.approve(root)[0]
    rc,z=t.recheck(root,2,"fixed")
    out["scope_with_expect"]["recheck_without_chapter_part"] = dict(exit=rc, codes=t.codes(z),status=z.get("audit",{}).get("status"))
    out["valid_scope"]=submit(root,["ch-2","cross"],"scope",["2","cross"])
    root = project("published-version")
    target = Path(t.page(root,"ch-2.html"))
    initial = status(root)
    def alter():
        t.edit(target,"50 / 5 = <strong>10</strong>","50 / 5 = <strong>100</strong>")
    a=t.scan(root)["audit"]
    alter()
    checked=status(root)
    b=t.scan(root)["audit"]
    out["published_page"] = dict(before=initial, after=checked, same_id=a["review_id"]==b["review_id"],
                                 incorrect_visible="50 / 5 = <strong>100</strong>" in t.read(target),
                                 draft_changed="50 / 5 = <strong>100</strong>" in t.read(t.draft(root,"2")),
                                 merged=submit(root,["ch-1","ch-2","ch-3","ch-4","cross"],tag=a["review_id"]))
    out["published_page"]["review_id_withheld"]=b["review_id"] is None
    assert t.build(root)[0]==0
    out["published_page"]["repaired_by_rebuild"]="50 / 5 = <strong>10</strong>" in t.read(target)
    root=project("missing-book")
    target=Path(t.page(root,"ch-2.html"))
    a=t.scan(root)["audit"]
    target.unlink()
    b=t.scan(root)["audit"]
    out["missing_page"]=dict(same_id=a["review_id"]==b["review_id"], validation=status(root),
                             merged=submit(root,["ch-1","ch-2","ch-3","ch-4","cross"],tag=a["review_id"]))
    root=project("rev-only")
    rel="ch2/2.1-central.md"
    src=Path(root,"sources/ch2/2.1 central.md")
    t.edit(src,"point 4","กรณีพิเศษใหม่")
    t.reextract(root,rel,[1,2,3,"กรณีพิเศษใหม่",5])
    assert t.sync(root,"--stamp")[0]==0
    plan=t.load_plan(root)
    plan["reextracted_reviewed"]=[rel]
    t.save_plan(root,plan)
    rc,z=t.sync(root,"--plan")
    doc=Path(t.draft(root,"2"))
    before=t.read(doc).split("\n",1)[1]
    blocked=t.build(root)[0]
    t.touch_draft(root,"2")
    after=t.read(doc).split("\n",1)[1]
    out["revision_only"]=dict(plan_exit=rc, assigned=z.get("write"),before=blocked,body_identical=before==after,
                              after=t.build(root)[0], validation=status(root),
                              new_text_in_page="กรณีพิเศษใหม่" in t.read(t.page(root,"ch-2.html")),
                              delta=t.scan(root)["level"]["write_delta"])
    import io
    import contextlib
    import check_thai
    root=Path(t.TMP,"thai-real")
    root.mkdir()
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        check_thai.example(root)
    root=str(root)
    out["thai_control"]=buf.getvalue().splitlines()
    src=Path(root,"sources/1 เวลารอ.md")
    def update_values(text):
        return text.replace("30 นาที","40 นาที").replace("50 ÷ 5 = 10","60 ÷ 5 = 12")
    t.write(src,update_values(t.read(src)))
    item=t.scan(root)["extract"][0]
    notes=update_values(check_thai.NOTES.format(**item))
    t.write(Path(root,item["extraction"]),notes)
    rc1,z1=t.sync(root,"--stamp")
    plan=t.load_plan(root)
    plan["reextracted_reviewed"]=[item["extraction"].split("extractions/")[1]]
    t.save_plan(root,plan)
    rc2,z2=t.sync(root,"--plan")
    doc=t.draft(root,"1",1)
    body=t.read(doc).split("\n",1)[1]
    before=t.build(root)[0]
    t.touch_draft(root,"1",1)
    rc3,z3=t.build(root)
    page=t.read(t.page(root,"ch-1.html"))
    out["thai_revision_only"]=dict(stamp=rc1, plan=rc2, assigned=z2.get("write"), before=before,
        body_identical=body==t.read(doc).split("\n",1)[1],build=rc3,validation=status(root),
        source_says_12="60 ÷ 5 = 12 นาที" in t.read(src),notes_say_12="60 ÷ 5 = 12 นาที" in notes,
        published_says_10="50 ÷ 5 = <strong>10 นาที" in page, delta=t.scan(root)["level"]["write_delta"])
    fixed=update_values(t.read(doc)).replace("50 ÷ 5 = <strong>10","60 ÷ 5 = <strong>12")
    t.write(doc,fixed)
    rc4,z4=t.build(root)
    out["thai_corrected"]=dict(build=rc4, validation=status(root),
        published_says_12="60 ÷ 5 = <strong>12 นาที" in t.read(t.page(root,"ch-1.html")))
    root=project("empty-figure")
    doc=t.draft(root,"3")
    text=t.read(doc)
    start=text.index('<figure id="fig-3-3-a"')
    end=text.index('</figure>',start)
    text=text[:text.index('>',start)+1]+text[end:]
    t.write(doc,text)
    rc,z=t.build(root)
    out["empty_figure"]=dict(build=rc,errors=t.codes(z,"errors"),validation=status(root),
        empty_in_page='data-supplement="S-3.3-a"></figure>' in t.read(t.page(root,"ch-3.html")))
    if "--browser" in sys.argv:
        browser_check()

def browser_check():
    from playwright.sync_api import sync_playwright
    root=project("browser-update")
    base=Path(root,"book").resolve().as_uri()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("BOOKKIT_BROWSER"))
        pg=browser.new_page(viewport={"width":1360,"height":900},reduced_motion="reduce")
        pg.goto(base+"/index.html")
        pg.wait_for_timeout(300)
        initial=pg.locator("#toc a.read").count()
        pg.goto(base+"/ch-2.html#sec-2-3")
        pg.wait_for_timeout(750)
        out["direct_link"]={"before":initial,"destination":pg.url.split("#")[-1],
                            "read":pg.locator("#toc a.read").evaluate_all("els=>els.map(e=>e.hash)")}
        pg.goto(base+"/ch-4.html#sec-4-2")
        pg.wait_for_timeout(700)
        pg.goto(base+"/index.html")
        pg.wait_for_timeout(300)
        last=pg.locator("#resume-link").get_attribute("href")
        plan=t.load_plan(root)
        plan["chapters"]=plan["chapters"][:3]
        t.save_plan(root,plan)
        Path(root,"sources/ch4/4 normal.md").unlink()
        assert t.sync(root,"--sources")[0]==0
        assert t.sync(root,"--plan")[0]==0
        assert t.build(root)[0]==0
        pg.reload()
        pg.wait_for_timeout(500)
        resume=pg.locator("#resume-link")
        href=resume.get_attribute("href")
        out["resume_after_removal"]=dict(previous=last,after=href,visible=resume.is_visible(),
              target_present=Path(root,"book",(href or "").split("#")[0]).is_file(),validation=status(root))
        browser.close()
try:
    run()
    assert not out["failed_stamp"]["plan_changed"] and out["failed_stamp"]["plan_exit"] == 0
    assert out["lines"]["stamp"] == 1 and out["lines"]["queue"] == 1
    assert out["scope_without_expect"]["codes"] == ["audit.scope"] and not out["scope_without_expect"]["report_created"]
    assert out["scope_with_expect"]["recheck_without_chapter_part"]["codes"] == ["audit.evidence"]
    assert out["valid_scope"]["audit"]["status"] == "clean"
    for label in ("published_page", "missing_page"):
        assert out[label]["merged"]["codes"] == ["audit.stale"] and not out[label]["same_id"]
    assert out["published_page"]["after"]["exit"] == 1 and out["published_page"]["repaired_by_rebuild"]
    assert out["revision_only"]["after"] == 1 and out["revision_only"]["delta"]
    assert out["thai_revision_only"]["build"] == 1 and out["thai_revision_only"]["delta"]
    assert out["thai_corrected"]["published_says_12"] and out["thai_corrected"]["validation"]["exit"] == 0
    assert "supplement.figure_empty" in out["empty_figure"]["errors"] and not out["empty_figure"]["empty_in_page"]
    if "--browser" in sys.argv:
        assert not set(out["direct_link"]["read"]) - {"#sec-2-3"}
        assert not out["resume_after_removal"]["visible"]
    for lv in (1,2):
        data=Path("preview",f"level-{lv}")
        assert "มีค่าต่ำสุด" in t.read(data/"ch-2.html") and "ไม่จำเป็นต้องเท่ากัน" in t.read(data/"ch-3.html")
    print(json.dumps(out,ensure_ascii=False,indent=2))
finally:
    shutil.rmtree(t.TMP)
