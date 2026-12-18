"""Run with python -B -X utf8 review/check.py from a Book Kit distribution root."""
import json, re, sys, tempfile, shutil
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tests").resolve()))
import run_tests as t

results = {}
def summary(root):
    _, v = t.validate(root)
    return {k:v.get(k) for k in ("status","problemCodes","warningCodes")}

def make(name):
    root = t.project(name)
    assert t.build(root)[0] == 0
    assert t.validate(root)[0] == 0
    return root

def run_probes():
    root = make("approval")
    _, merged = t.audit_with_finding(root)
    code = merged["audit"]["confirmation"]
    rejected = t.sync(root, "--set-audit", "approved")[0]
    src = Path(root,"sources/ch2/2.1 central.md")
    t.write(src,t.read(src)+"\nNew fact after audit\n")
    changed = t.scan(root)
    accepted, approval = t.approve(root, code)
    results["confirmation"] = dict(no_code_exit=rejected, changed=changed["extract"][0]["reason"],
          previous_code_after_source_edit_exit=accepted, status=approval.get("audit",{}).get("status"))
    root = make("full")
    t.write(Path(root,".book-state/audits/audit-1.part-cross.json"),json.dumps(dict(mode="cross", level=2, findings=[])))
    rc, partial = t.sync(root,"--merge-audit","--mode","full","--expect","cross")
    results["full_missing_chapters"] = dict(actual_chapters=t.scan(root)["chapters"],exit=rc,audit=partial.get("audit"))
    root = make("stamp")
    src = Path(root,"sources/ch2/2.1 central.md")
    ex = Path(t.extraction(root,"ch2/2.1-central.md"))
    t.write(src,"ตัวอย่างข้อมูลมี 10 ค่า\n")
    t.scan(root)
    t.write(ex,'---\nsource: sources/ch2/2.1 central.md\nchapter: "2"\n---\n# Units\n## U1 [l.1] (important) ตัวอย่าง\n- teaches: ตัวอย่างข้อมูลมี 10 ค่า\n- visual: none\n')
    t.write(src,"ตัวอย่างข้อมูลมี 25 ค่า\n")
    rc, stamp = t.sync(root,"--stamp")
    results["edit_before_stamp"] = dict(exit=rc,problems=stamp["problems"],source=t.read(src).strip(),
              extracted=re.search("teaches: (.*)", t.read(ex))[1],extract_queue=t.scan(root)["extract"])
    root = make("missed")
    src = Path(root,"sources/ch1/1 intro.md")
    raw = t.read(src)
    ex = Path(t.extraction(root,"ch1/1-intro.md"))
    t.write(src,raw+"ข้อยกเว้นสำคัญ ห้ามใช้วิธีนี้เมื่อจำนวนข้อมูลเป็นศูนย์\n")
    text = re.sub(r"^sha256: .*\n","", t.read(ex),flags=re.M)
    t.write(ex,re.sub(r"\[§(\d+)\]",lambda m:f"[l.{int(m[1])+2}]",text))
    rc, stamp = t.sync(root,"--stamp")
    results["unread_last_line"] = dict(exit=rc,problems=stamp["problems"],warnings=stamp["warnings"],extract_queue=t.scan(root)["extract"],validation=summary(root))
    root = make("content")
    draft = t.draft(root,"2")
    t.edit(draft,"ถ้าจำนวนข้อมูลเป็นเลขคู่ ให้เฉลี่ยสองค่าตรงกลาง","ถ้าจำนวนข้อมูลเป็นเลขคู่ ให้เลือกค่าที่มากที่สุด")
    assert "ให้เลือกค่าที่มากที่สุด" in t.read(draft)
    t.build(root)
    results["wrong_median_rule"] = summary(root)
    root = make("budget")
    t.set_config(root,raw={"audit":{"max_source_spot_checks":1}})
    status = t.scan(root)
    results["budget"] = dict(total=status["config"]["max_source_spot_checks"],chapters=len(status["chapters"]),
                            suggested_per_chapter=status["audit"]["spot_checks_per_chapter"])
    root = make("duplicate")
    src = Path(root,"sources/ch1/1 intro.md")
    dup = src.with_name("1 copy.md")
    shutil.copyfile(src,dup)
    ex = Path(t.extraction(root,"ch1/1-intro.md"))
    copy = Path(t.extraction(root,"ch1/1-copy.md"))
    t.write(copy,t.read(ex).replace("1 intro.md","1 copy.md"))
    plan = t.load_plan(root)
    t.section(plan,"1")["merged"] = ["ext:ch1/1-copy.md#U1-U6"]
    t.save_plan(root,plan)
    t.sync(root,"--plan")
    t.touch_draft(root,"1")
    t.build(root)
    before = summary(root)
    t.run("scan_sources.py","--commit",root=root)
    dup.unlink()
    state = t.scan(root)
    rc, out = t.sync(root,"--sources")
    results["duplicate_removed"] = dict(before=before,diff=state["diff"],state=state.get("state"),removed=out.get("removedExtractions"),orphan=copy.is_file(),validation=summary(root))
    root=make("fresh")
    src=Path(root,"sources/ch2/2.1 central.md")
    t.run("scan_sources.py","--commit",root=root)
    t.write(src,t.read(src).replace("point 1", "edited point 1"))
    checks, build = t.build(root, "--check")
    built, out = t.build(root)
    results["changed_source_build"] = dict(check=checks,build=built,status=out.get("status"),validation=summary(root))

try:
    run_probes()
    print(json.dumps(results,indent=2,ensure_ascii=False))
finally:
    shutil.rmtree(t.TMP)
