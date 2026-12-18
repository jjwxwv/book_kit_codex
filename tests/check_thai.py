"""Run a source-to-book example using hand-authored Thai notes and drafts."""
import json
import shutil
import tempfile
from pathlib import Path

from make_fixture import FIX, run, set_config, write


TITLE = "เวลารอรถของนักเรียน"
NOTES = """---
source: {path}
read_id: {read_id}
chapter: "1"
---

# Units

## U1 [l.1-2] (important) ระยะเวลารอ
- teaches: 4, 5, 5, 6 และ 30 นาทีในห้าวัน รถเสียวันสุดท้าย
- visual: none

## U2 [l.3] (critical) ค่าเฉลี่ย
- teaches: ผลรวมหารจำนวนวัน 50 ÷ 5 = 10 นาที
- visual: none

## U3 [l.4] (critical) มัธยฐาน
- teaches: จำนวนคี่ เรียงแล้วเลือกค่าตรงกลาง ลำดับที่ 3 ได้ 5 นาที
- visual: none

## U4 [l.5] (important) เลือกค่ากลาง
- teaches: วันรถเสีย 30 นาทีดึงค่าเฉลี่ยขึ้น มัธยฐานแทนวันทั่วไป
- visual: none

# Key verbatim

none
"""
DRAFTS = {
    1: """<p class="lead">รอรถ 5 วัน นาน 4, 5, 5, 6 และ 30 นาที วันสุดท้ายรถเสีย</p>
<ul><li>ค่าเฉลี่ย = ผลรวม ÷ จำนวนวัน = 50 ÷ 5 = <strong>10 นาที</strong></li>
<li>มัธยฐานเมื่อจำนวนข้อมูลเป็นคี่ ให้เรียงแล้วเลือกค่ากลาง ลำดับที่ 3 คือ <strong>5 นาที</strong></li></ul>
<div class="callout summary"><ul><li>ใช้มัธยฐานแทนวันทั่วไป เพราะวันรถเสียที่รอ 30 นาทีดึงค่าเฉลี่ยขึ้น</li></ul></div>
<div class="callout recall"><ul><li>ทำไมค่าเฉลี่ยจึงสูงกว่ามัธยฐาน <a href="#sec-1">ทวนวิธีคิด</a></li></ul></div>""",
    2: """<p class="lead">ถ้าเพื่อนถามว่าปกติต้องรอรถกี่นาที เราควรตอบ 5 หรือ 10 นาที?</p>
<p>นักเรียนจดเวลารอรถห้าวัน ได้ 4, 5, 5, 6 และ 30 นาที วันสุดท้ายรถเสียจึงรอนานเป็นพิเศษ</p>
<p>การหาค่าเฉลี่ยเลขคณิตเริ่มจากบวกเวลาทุกวัน ได้ 4 + 5 + 5 + 6 + 30 = 50 นาที
แล้วหารด้วยจำนวนวันที่จด จึงได้ 50 ÷ 5 = <strong>10 นาที</strong> วันรถเสียเพียงวันเดียวดึงค่าเฉลี่ยขึ้น</p>
<p>ลองเรียงเวลาจากน้อยไปมาก เมื่อจำนวนข้อมูลเป็นคี่ มัธยฐานคือค่าตรงกลาง
ในชุดนี้คือค่าลำดับที่ 3 ซึ่งเท่ากับ <strong>5 นาที</strong> จึงเหมาะจะใช้บอกเวลารอในวันทั่วไป</p>
<div class="callout summary"><ul><li>ค่าเฉลี่ยใช้เวลารอทุกวัน ส่วนมัธยฐานดูตำแหน่งตรงกลางของข้อมูลที่เรียงแล้ว</li></ul></div>"""
}


def example(root):
    def cli(script, *args):
        result = run(script + ".py", *args, root=root)
        assert result.returncode == 0, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    cli("init_project", "--title", TITLE)
    source = Path(FIX, "thai", "1 เวลารอ.md")
    shutil.copyfile(source, root / "sources" / source.name)
    entry, = cli("scan_sources", "--status")["extract"]
    write(str(root / entry["extraction"]), NOTES.format(**entry))
    assert cli("sync_state", "--stamp")["units"] == 4
    rel = entry["extraction"].split("extractions/")[1]
    section = dict(id="1", title_th=TITLE, priority="critical", covers=[f"ext:{rel}#U1-U4"])
    chapter = dict(id="1", title_th=TITLE, page="ch-1.html", sections=[section])
    plan = dict(planVersion=2, bookTitle=TITLE, chapters=[chapter], omitted=[])
    write(str(root / ".book-state/plan/book-plan.json"), json.dumps(plan, ensure_ascii=False))
    for level, content in DRAFTS.items():
        set_config(root, level=level, slug="wait-time")
        assert "1" in cli("sync_state", "--plan")["write"]
        draft = root / f".book-state/drafts/L{level}/ch-1.html"
        write(str(draft), f'<!-- book-kit:draft chapter="1" level="{level}" -->\n{content}\n')
        assert cli("build_book", "--check")["published"] is False
        assert cli("build_book")["level"] == level
        validation = cli("validate_book")
        assert validation["status"] == "PASS" and not validation["warnings"], validation
        page = (root / "book/ch-1.html").read_text(encoding="utf-8")
        for term in ("4, 5, 5, 6 และ 30", "50 ÷ 5", "10 นาที", "ลำดับที่ 3", "5 นาที", "วันทั่วไป", "รถเสีย"):
            assert term in page, term
        audit = cli("scan_sources", "--commit")["audit"]
        assert audit["review_id"]
        for part in ("ch-1", "cross"):
            path = root / f".book-state/audits/audit-{audit['next']}.part-{part}.json"
            write(str(path), json.dumps(dict(review_id=audit["review_id"], level=level, findings=[])))
        assert cli("sync_state", "--merge-audit", "--mode", "full")["audit"]["status"] == "clean"
        print(f"PASS Thai source L{level} / 4 units, 0 validation warnings, expected content, simulated audit")
    set_config(root, level=1)
    assert not cli("sync_state", "--plan")["write"]
    assert cli("build_book")["level"] == 1
    assert cli("validate_book")["status"] == "PASS"
    print("PASS L2 to L1 reuses the original draft")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="book-kit-thai-") as temp:
        example(Path(temp))
