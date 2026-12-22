# -*- coding: utf-8 -*-
"""Original Thai micro-lessons for a local acceptance test. No real textbook or approval data."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def lesson(title, topic, key, source, lead, flow, change, question, **kw):
    return dict(
        title=title,
        topic=topic,
        key=key,
        source=source,
        lead=lead,
        flow=flow,
        change=change,
        question=question,
        **kw,
    )


lessons = [
    lesson(
        "คณิตศาสตร์",
        "ค่าเฉลี่ยเลขคณิต",
        "ค่าเฉลี่ย",
        "กำหนดให้มีดินสอในกล่องสามใบ 2, 4 และ 6 แท่ง รวม 12 แบ่งเท่ากันได้ 4 ถ้าใบสุดท้ายมี 9 ค่าเฉลี่ยเป็น 5 เพราะผลรวมเพิ่ม 3 จาก 3 กล่อง",
        "ถ้าจะแบ่งดินสอให้แต่ละกล่องมีจำนวนเท่ากัน เราควรใส่กล่องละกี่แท่ง",
        "ผลรวม 2 + 4 + 6 เท่ากับ 12 เมื่อแบ่งเท่า ๆ กันทั้งสามกล่องจึงได้กล่องละ 4 แท่ง",
        "ถ้ากล่องสุดท้ายเพิ่มจาก 6 เป็น 9 ผลรวมเพิ่ม 3 แต่จำนวนกล่องคงเดิม ค่าเฉลี่ยจึงเพิ่ม 1 เป็น 5",
        "ถ้าดินสอเพิ่ม 3 แท่ง เหตุใดค่าเฉลี่ยจึงเพิ่มเพียง 1",
        extra='<div class="callout formula"><p>ค่าเฉลี่ย = ผลรวม ÷ จำนวนกล่อง</p><p class="where">ให้นับทุกกล่องรวมทั้งกล่องที่ว่าง และต้องมีอย่างน้อยหนึ่งกล่อง</p></div>',
    ),
    lesson(
        "ฟิสิกส์",
        "ระยะทางของรถของเล่น",
        "อัตราเร็ว",
        "รถวิ่งด้วยอัตราเร็วคงที่ 2 เมตรต่อวินาที เป็นเวลา 3 วินาที ได้ 6 เมตร เมื่อเพิ่มเวลาเป็น 4 วินาทีได้ 8 เมตร ถ้ารถช้าลงระยะต่อวินาทีจะเปลี่ยนไป",
        "ดูรถของเล่นเคลื่อนที่ทีละวินาที จะรู้ได้อย่างไรว่ารถไปไกลเท่าไร",
        "รถวิ่งด้วยอัตราเร็วคงที่ วินาทีละ 2 เมตร ผ่านไปสามวินาทีจึงครอบคลุม 2 + 2 + 2 หรือ 6 เมตร",
        "ถ้าให้วิ่งต่ออีกหนึ่งวินาทีจะได้ 8 เมตร ข้อนี้ใช้ระยะเท่าเดิมทุกวินาทีจึงใช้ตรง ๆ ไม่ได้เมื่อรถช้าลง",
        "จะบวกระยะครั้งละสองเมตรได้เสมอหรือไม่",
    ),
    lesson(
        "ภาษาอังกฤษ",
        "เลือกรูปกริยาตามประธาน",
        "walks",
        "ประโยคบอกเล่าแบบปัจจุบัน ใช้ She walks และ They walk ตามรูปประธาน ในตัวอย่างนี้เมื่อเปลี่ยนประธาน กริยาก็เปลี่ยน",
        "ทำไมบางครั้งจึงเติม s ท้ายคำกริยา ลองดูประโยคบอกเล่าสองประโยค",
        "ในประโยค She walks ประธาน She เป็นบุรุษที่สามเอกพจน์ กริยา walk จึงเติม s",
        "ถ้าเปลี่ยนประธานเป็น They ให้ใช้ They walk เพราะประธานเปลี่ยนแล้ว จึงไม่เติม s ในตัวอย่างนี้",
        "เมื่อแทน She ด้วย They กริยาจะเปลี่ยนอย่างไร",
    ),
    lesson(
        "ประวัติศาสตร์",
        "ช่วงเวลาที่หลักฐานบอกได้",
        "บันทึก",
        "เมืองสมมุติมีบันทึกวันที่ 10 ว่าเห็นสะพาน และบันทึกวันที่ 8 ว่าข้ามสะพานเดียวกันได้แล้ว ทั้งคู่ไม่ได้ระบุวันสร้าง",
        "หลักฐานที่ลงวันที่ชัดเจนบอกวันสร้างสะพานได้เสมอหรือไม่",
        "บันทึกวันที่ 10 บอกว่าในวันนั้นผู้เขียนเห็นสะพาน เราจึงยืนยันได้เพียงว่าสะพานมีอยู่แล้วในวันนั้น",
        "เมื่อพบบันทึกวันที่ 8 ว่าข้ามสะพานเดียวกันได้ เราเลื่อนวันที่ยืนยันได้เร็วขึ้นอีกสองวัน แต่ยังระบุวันสร้างไม่ได้",
        "เพราะเหตุใดวันที่พบหลักฐานจึงต่างจากวันสร้างสะพาน",
    ),
    lesson(
        "วรรณคดีไทย",
        "ภาพและเสียงในบทกวี",
        "เสียงฝน",
        "แสงจันทร์ทาบชานเรือน / เสียงฝนแตะชายคา วรรคแรกใช้ภาพ วรรคหลังใช้เสียง",
        "ลองอ่านสองวรรคนี้แล้วแยกสิ่งที่เห็นออกจากสิ่งที่ได้ยิน",
        "คำว่าแสงจันทร์ทำให้นึกถึงภาพสว่างบนชานเรือน ผู้อ่านจึงจินตนาการภาพจากวรรคแรกได้",
        "วรรคหลังใช้เสียงฝนชวนให้ได้ยินเสียงกระทบชายคา ทั้งสองวรรคเล่าฉากเดียวกันผ่านคนละประสาทสัมผัส",
        "คำใดให้ภาพและคำใดให้เสียง",
        verse="แสงจันทร์ทาบชานเรือน\nเสียงฝนแตะชายคา",
    ),
    lesson(
        "ศิลปะ",
        "ตำแหน่งและสมดุล",
        "สมดุล",
        "จุดสองจุดขนาดเท่ากันวางห่างแกนกลางด้านละ 30 หน่วย เกิดสมดุลแบบสมมาตร ถ้าย้ายจุดขวาออกไปอีกสิบหน่วย สมมาตรแบบสะท้อนหายไป",
        "ลองพับภาพตามเส้นกึ่งกลาง จุดสองจุดจะซ้อนกันหรือไม่",
        "จุดทั้งสองอยู่ห่างเส้นกลางข้างละ 30 หน่วย เมื่อพับจึงทับกันพอดี แสดงสมดุลแบบสมมาตร",
        "ถ้าย้ายจุดขวาออกไปอีกสิบหน่วย ระยะจะไม่เท่ากัน เมื่อพับแล้วจุดจึงไม่ทับกัน",
        "จุดขวาต้องอยู่ตรงไหนจึงจะพับทับจุดซ้ายได้",
        figure='<figure id="fig-6-1-a"><svg viewBox="0 0 200 70" role="img" aria-label="จุดห่างแกนเท่ากัน"><path d="M100 5V65" stroke="var(--line)"/><circle cx="70" cy="35" r="6" fill="var(--accent)"/><circle cx="130" cy="35" r="6" fill="var(--accent)"/></svg><figcaption>จุดซ้ายอยู่ที่ตำแหน่งเจ็ดสิบ จุดขวาอยู่ที่ตำแหน่งหนึ่งร้อยสามสิบ</figcaption></figure>',
    ),
    lesson(
        "ภูมิศาสตร์",
        "อ่านมาตราส่วนของแผนที่",
        "มาตราส่วน",
        "แผนที่กำหนด 1 เซนติเมตรแทน 2 กิโลเมตร เริ่มวัดระยะบนแผนที่แล้วคูณด้วย 2 วัดได้ 3 เซนติเมตรจึงเท่ากับ 6 กิโลเมตร ถ้ามาตราส่วนเปลี่ยนเป็น 1 ต่อ 1 กิโลเมตรได้ 3 กิโลเมตร",
        "เส้นยาวเท่ากันบนแผนที่สองใบจะแทนระยะจริงเท่ากันหรือไม่",
        "เมื่อมาตราส่วนระบุว่าหนึ่งเซนติเมตรแทนสองกิโลเมตร เส้นยาวสามเซนติเมตรจึงแทนระยะจริงหกกิโลเมตร",
        "ถ้ามาตราส่วนเปลี่ยนเป็นหนึ่งเซนติเมตรแทนหนึ่งกิโลเมตร เส้นเดิมจะแทนเพียงสามกิโลเมตร",
        "ต้องดูข้อมูลใดก่อนเปรียบเทียบระยะทางระหว่างแผนที่สองใบ",
        flags="procedure",
        extra="<ol><li>วัดเส้นบนแผนที่เป็นเซนติเมตร</li><li>คูณด้วยจำนวนกิโลเมตรที่แทนด้วยหนึ่งเซนติเมตร</li></ol>",
    ),
    lesson(
        "คำศัพท์ภาษาไทย",
        "ความหมายของสำนวน",
        "ขยัน",
        "คำว่าเอาการเอางาน หมายถึงขยันและตั้งใจทำงาน คำนี้เป็นคำบอกลักษณะคน นิยามนี้มาจากส่วนท้ายของบท",
        "ถ้าเพื่อนตั้งใจทำงาน เราจะใช้คำใดบรรยายลักษณะนี้",
        "เอาการเอางาน หมายถึงขยันและตั้งใจทำงาน ใช้บอกลักษณะของคน",
        "ตัวอย่างประโยค เพื่อนของฉันเป็นคนเอาการเอางาน",
        "เอาการเอางานหมายถึงอะไร",
        gap="ไม่มีนิยามคำว่าเอาการเอางานเมื่อปรากฏครั้งแรก ให้นำความหมายในตอนท้ายมาสอนไว้ก่อน",
    ),
]

GOALS = {
    1: {"calculation": ("method", "interpretation", "ดินสอที่เพิ่มสามแท่งแบ่งได้กล่องละหนึ่งแท่งเมื่อจำนวนกล่องคงที่")},
    2: {"mechanism": ("flow", "change", "ถ้ารถช้าลงจะใช้ระยะสองเมตรทุกรอบไม่ได้แล้ว")},
    3: {"language": ("context", "usage", "เมื่อเปลี่ยนจาก She เป็น They ให้เอาตัว s ออกจาก walks")},
    4: {"history": ("source", "inference", "หลักฐานชิ้นใหม่ยืนยันว่าสะพานมีอยู่ไม่ช้ากว่าวันที่แปด แต่ไม่บอกวันสร้าง")},
    5: {"interpretation": ("detail", "reading", "แสงจันทร์สื่อภาพที่เห็น ส่วนฝนแตะชายคาสื่อสิ่งที่ได้ยิน")},
    6: {"visual": ("feature", "relationship", "จุดจะพับทับกันได้เมื่ออยู่คนละด้านและห่างแกนกลางเท่ากันในแนวเดียวกัน")},
    7: {
        "procedure": ("step", "check", "วัดความยาวก่อนแล้วตรวจมาตราส่วนของแผนที่แต่ละใบ"),
        "calculation": ("method", "interpretation", "ระยะในแผนที่คูณตัวคูณตามมาตราส่วนจึงได้หกหรือสามกิโลเมตร"),
    },
    8: {"concept": ("meaning", "example", "คนที่ตั้งใจทำงานบรรยายได้ว่าเป็นคนเอาการเอางาน")},
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(data, encoding="utf8", newline="\n")


def cli(base, root, script, *args, probe=False):
    p = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(base / "plugins/book-kit/skills/book-kit/scripts" / (script + ".py")),
            *args,
            "--root",
            str(root),
        ],
        capture_output=True,
    )
    if p.returncode and not probe:
        raise RuntimeError(script + " " + (p.stderr or p.stdout).decode("utf8")[:1450])
    if script == "init_project":
        return {}
    return json.loads(p.stdout)


def generate(base, root, l=2, variant="standard"):
    title = "ตัวอย่างทดสอบ 8 วิชา"
    root.mkdir()
    state = root / ".book-state"
    cli(base, root, "init_project", "--title", title, "--level", str(l))
    for i, d in enumerate(lessons, 1):
        write(root / f"sources/ch{i}/{i}.md", d["topic"] + "\n" + d["source"] + "\n")
    plan = {"planVersion": 5 if variant == "legacy" else 6, "bookTitle": title, "chapters": [], "omitted": []}
    status = cli(base, root, "scan_sources", "--status")
    assert len(status["extract"]) == len(lessons)
    for entry in status["extract"]:
        c = entry["chapter"]
        d = lessons[int(c) - 1]
        flags = d.get("flags", "")
        ext = f"""---
source: {entry["path"]}
read_id: {entry["read_id"]}
chapter: "{c}"
---
# Overview
{d["title"]}
# Units
## U1 [l.1-2] (important) {d["topic"]}
- teaches: {d["source"]}
- keys: {d["key"]}
- visual: none
"""
        if flags:
            ext += f"- flags: {flags}\n"
        if d.get("gap") and variant == "glossary":
            ext += "- learning-gap: " + d["gap"] + "\n"
        write(root / entry["extraction"], ext)
        sid = c + ".1"
        sec = {"id": sid, "title_th": d["topic"], "priority": "important", "covers": [f"ext:ch{c}/{c}.md#U1"]}
        if variant != "legacy":
            sec["learning_goals"] = list(GOALS[int(c)])
        if c == "8":
            sec["notes"] = "ใช้ความหมายจากตอนท้ายของแหล่งเดิม ชี้แจงก่อนอ่านตัวอย่าง"
        plan["chapters"].append(dict(id=c, title_th=d["title"], page=f"ch-{c}.html", sections=[sec]))
    cli(base, root, "sync_state", "--stamp")
    write(state / "plan/book-plan.json", plan)
    if variant == "legacy":
        # A pre-existing project has no policy file when first opened in this package.
        (state / "plan/legacy-goals.json").unlink(missing_ok=True)
    cli(base, root, "sync_state", "--plan")
    for c, d in enumerate(lessons, 1):
        h = f"""<!-- book-kit:draft chapter="{c}" level="{l}" rev="1" -->
<p class="lead">{d["lead"]}</p>
<h2 id="sec-{c}-1">{c}.1 {d["topic"]}</h2>
"""
        if "verse" in d:
            v = d["verse"]
            h += (
                "<pre>" + v + "</pre>" if variant == "verse" else "<p>" + v.replace("\n", "<br>") + "</p>"
            ) + "\n"
        h += d.get("extra", "") + d.get("figure", "") + "\n"
        if c == 6 and variant == "caption":
            h = h.replace("จุดซ้ายอยู่ที่ตำแหน่งเจ็ดสิบ จุดขวาอยู่ที่ตำแหน่งหนึ่งร้อยสามสิบ", d["flow"] + " " + d["change"])
        elif c == 2 and variant in ("thin", "missing"):
            h += "<p>อัตราเร็วเป็นหัวข้อสำคัญของบทนี้ ทุกคนควรทำความเข้าใจเรื่องนี้และทบทวนด้วยตัวเองก่อนเรียนบทถัดไป</p>"
        elif c == 2 and variant == "hidden":
            # Keep a visible introduction so the test can reach the evidence gate.
            h += "<p>ลองสังเกตอัตราเร็วของรถจากการทดลองครั้งนี้</p>"
            h += '<div style="display:none">' + d["flow"] + " " + d["change"] + "</div>"
        elif l == 2:
            h += "<p>" + d["flow"] + "</p>\n<p>" + d["change"] + "</p>\n"
        else:
            h += "<p>" + d["source"] + "</p>\n"
        if c == 7:
            h = h.replace("</ol>\n", '</ol>\n<div class="callout example">') + "</div>\n"
        h += f'<div class="callout summary"><p>{d["topic"]} — {d["key"]}</p></div>\n'
        if l == 1:
            h += f'<div class="callout recall"><ul><li>{d["question"]} <a href="#sec-{c}-1">{c}.1</a></li></ul></div>'
        write(state / f"drafts/L{l}/ch-{c}.html", h)
    cli(base, root, "build_book")
    v = cli(base, root, "validate_book")
    cli(base, root, "scan_sources", "--commit")
    return v


def simulate(base, root, ids, pairs, level=2, variant="standard", number=1):
    # Negative controls deliberately submit incomplete or misplaced evidence in disposable copies.
    snapshot = cli(base, root, "scan_sources", "--status")["audit_snapshot"]
    for c in ids + ["cross"]:
        part = dict(mode="cross", level=level, snapshot=snapshot, findings=[])
        if c != "cross":
            part.update(mode="chapter", chapter=str(c))
            if c in pairs:
                d = lessons[c - 1]
                for goal, (first, second, answer) in GOALS[c].items():
                    pair = {first: d["flow"], second: d["change"], "answer": answer}
                    if variant == "thin" and c == 2:
                        pair = dict(
                            flow="อัตราเร็วเป็นหัวข้อสำคัญของบทนี้", change="ทุกคนควรทำความเข้าใจเรื่องนี้และทบทวนด้วยตัวเอง"
                        )
                    if variant == "partial" and c == 7 and goal == "procedure":
                        continue
                    if variant == "repeated" and c == 4:
                        pair["answer"] = pair[first]
                    if goal == "mechanism":
                        part.update(mechanisms={f"{c}.1": pair})
                    else:
                        part.setdefault("understanding", {}).setdefault(f"{c}.1", {})[goal] = pair
        write(
            root
            / f".book-state/audits/audit-{number}.part-{'cross' if c == 'cross' else 'ch-' + str(c)}.json",
            part,
        )
    return cli(
        base,
        root,
        "sync_state",
        "--merge-audit",
        "--mode",
        "full" if len(ids) == 8 else "scope",
        "--expect",
        *[str(i) for i in ids],
        "cross",
        probe=True,
    )


def run_checks(base, out):
    output = []
    for variant in (
        "standard",
        "review",
        "legacy",
        "verse",
        "glossary",
        "caption",
        "hidden",
        "thin",
        "missing",
        "partial",
        "repeated",
    ):
        root = out / variant
        lvl = 1 if variant == "review" else 2
        v = generate(base, root, lvl, variant)
        ids = list(range(1, 9))
        targets = list(v["stats"].get("mechanism_sections", {}))
        pairs = [] if variant in ["review", "legacy"] else ids.copy()
        if variant == "missing":
            pairs.remove(2)
        a = simulate(base, root, ids, pairs, lvl, variant=variant)
        result = dict(
            case=variant,
            level=lvl,
            validation=v["status"],
            warnings=[w["code"] + " " + w["detail"].split(":")[0] for w in v["warnings"]],
            targets=targets,
            merge=a.get("audit", {}).get("status") or a["status"],
            errors=a.get("problems", []),
        )
        print(variant, v["status"], targets, result["merge"], str(result["errors"])[:85], flush=True)
        errors = {
            "caption": "audit.understanding",
            "hidden": "audit.mechanism",
            "thin": "audit.understanding",
            "missing": "audit.mechanism",
            "partial": "audit.understanding",
            "repeated": "audit.understanding",
        }
        assert v["status"] == "PASS" and targets == (["2"] if pairs else []), result
        if variant in errors:
            assert result["merge"] == "FAIL" and [e["code"] for e in result["errors"]] == [errors[variant]], (
                result
            )
            assert (root / ".book-state/audits/audit-1.part-cross.json").is_file()
        else:
            assert result["merge"] == "clean", result
        if variant == "standard":
            report = json.loads((root / ".book-state/audits/audit-1.json").read_text(encoding="utf8"))
            assert len(report["understanding"]) == 7 and set(report["understanding"]["7.1"]) == {
                "procedure",
                "calculation",
            }
        output.append(result)
        write(out / "results.json", output)
    return output


def moves(base, out):
    records = []
    for name, pairs in [
        ("valid", ["1=9", "1.1=9.2"]),
        ("orphan", ["1=9", "1.1=2.2"]),
        ("prior", ["1=9"]),
        ("direct", ["1=9", "1.1=2.2"]),
    ]:
        root = out / name
        shutil.copytree(out / "standard", root)
        pp = root / ".book-state/plan/book-plan.json"
        if name == "prior":
            plan = json.loads(pp.read_text(encoding="utf8"))
            plan["chapters"][1]["sections"][0]["prerequisites"] = ["1.1"]
            write(pp, plan)
            cli(base, root, "sync_state", "--plan")
        plan = json.loads(pp.read_text(encoding="utf8"))
        if name != "direct":
            plan["renumber_request"] = pairs
        write(pp, plan)
        before = pp.read_bytes()
        r = (
            cli(base, root, "sync_state", "--plan", probe=True)
            if name != "direct"
            else cli(base, root, "sync_state", "--renumber", *pairs, probe=True)
        )
        chg = pp.read_bytes() != before
        p = json.loads(pp.read_text(encoding="utf8"))
        m = next(ch for ch in p["chapters"] if ch["id"] in ("1", "9"))
        a = r if name != "direct" else cli(base, root, "sync_state", "--plan", probe=True)
        result = dict(
            case=name,
            requested=pairs,
            request_status=r["status"],
            next_plan=a["status"],
            changed=chg,
            chapter=m["id"],
            section=m["sections"][0]["id"],
            errors=r.get("problems", [])[:2],
        )
        if name == "valid":
            assert (m["id"], m["sections"][0]["id"]) == ("9", "9.2") and r["status"] == "OK"
        else:
            assert r["status"] == "FAIL" and not chg, result
        if name == "direct":
            assert a["status"] == "OK"
        records.append(result)
        print(result, flush=True)
    write(out / "moves.json", records)
    return records


def browser_checks(base, out):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["BOOK_KIT_BROWSER"])
        layout = []
        for variant in ("standard", "review"):
            for width in (390, 1280):
                pg = browser.new_page(
                    viewport={"width": width, "height": 840}, reduced_motion="reduce", color_scheme="light"
                )
                pg.set_default_timeout(4000)
                for i in range(1, 9):
                    pg.goto((out / variant / f"book/ch-{i}.html").as_uri())
                    assert pg.locator(f"main #sec-{i}-1").count() == 1
                    assert pg.locator("#progress").count() == 1
                    assert pg.locator("#toc-open").count() == 1
                    pg.evaluate("document.fonts.ready")
                    ov = pg.evaluate("document.documentElement.scrollWidth - innerWidth")
                    if ov > 1:
                        layout.append((variant, width, i, ov))
                    if i == 1:
                        pg.locator("#theme-toggle").click()
                        assert pg.locator("html").get_attribute("data-theme") == "dark"
                pg.close()
        facts = {"views": 32, "overflow": layout}
        for variant, term in [("hidden", lessons[1]["flow"]), ("caption", lessons[5]["flow"])]:
            pg = browser.new_page()
            pg.goto(
                (out / variant / ("book/ch-2.html" if variant == "hidden" else "book/ch-6.html")).as_uri()
            )
            facts[variant + "_visible"] = term in pg.locator("main").inner_text()
            pg.close()
        assert not layout and not facts["hidden_visible"] and facts["caption_visible"], facts
        write(out / "browser.json", facts)
        print(facts, flush=True)
        browser.close()


def reuse(base, out):
    from playwright.sync_api import sync_playwright

    dest = out / "replace"
    shutil.copytree(out / "standard", dest)
    pp = dest / ".book-state/plan/book-plan.json"
    index = (dest / "book/index.html").as_uri()
    plan = json.loads(pp.read_text(encoding="utf8"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["BOOK_KIT_BROWSER"])
        offline = browser.new_page()
        online = browser.new_page()
        for p in (offline, online):
            p.goto(index)
            p.evaluate("""() => {
                const k = Object.keys(localStorage).find(x => x.endsWith(':idEpoch')).replace(/idEpoch$/, '');
                const t = JSON.parse(localStorage.getItem(k + 'readTitles'));
                localStorage.setItem(k + 'read', JSON.stringify(['8.1']));
                localStorage.setItem(k + 'last', JSON.stringify({id:'8.1',href:'ch-8.html#sec-8-1',title:t['8.1']}));
            }""")
            p.reload()
            assert p.locator("#resume-link").is_visible()
        old = plan["chapters"].pop()
        write(pp, plan)
        (dest / "sources/ch8/8.md").rename(out / "old8.md")
        cli(base, dest, "sync_state", "--sources")
        cli(base, dest, "sync_state", "--plan")
        cli(base, dest, "build_book")
        cli(base, dest, "scan_sources", "--commit")
        online.reload()
        assert not online.locator("#resume-link").is_visible()
        plan = json.loads(pp.read_text(encoding="utf8"))
        plan["renumber_request"] = ["7=8"]
        write(pp, plan)
        cli(base, dest, "sync_state", "--plan")
        cli(base, dest, "build_book")
        cli(base, dest, "validate_book")
        outcome = {"deleted": old["title_th"], "new": plan["chapters"][-1]["title_th"]}
        for p, label in ((offline, "skipped"), (online, "visited")):
            p.reload()
            outcome[label] = {
                "resume": p.locator("#resume-link").is_visible(),
                "read": p.locator('.agenda-secs a.read[href$="#sec-8-1"]').count(),
                "href": p.locator("#resume-link").get_attribute("href"),
            }
        print(outcome, flush=True)
        for name in ("visited", "skipped"):
            assert not outcome[name]["read"] and not outcome[name]["resume"], outcome
        write(out / "reuse.json", outcome)
        browser.close()


def upgrade(base, old, out):
    root = out / "upgrade"
    v = generate(old, root, 2, "legacy")
    a = simulate(old, root, list(range(1, 9)), [], 2)
    assert a["audit"]["status"] == "clean"
    s = cli(base, root, "scan_sources", "--status")
    p = cli(base, root, "sync_state", "--plan")
    cli(base, root, "build_book")
    v2 = cli(base, root, "validate_book")
    after = cli(base, root, "scan_sources", "--commit")
    now = cli(base, root, "scan_sources", "--status")
    result = dict(
        old=v["stats"]["kit"],
        new=v2["stats"]["kit"],
        render=s.get("render"),
        extract=len(s["extract"]),
        drafts=len(p.get("write", {})),
        targets=v2["stats"].get("mechanism_sections", {}),
        committed=after.get("audit", {}).get("review_chapters", []),
        pending=now.get("audit", {}).get("review_chapters", []),
        latest=now.get("audit", {}).get("status"),
    )
    print(result, flush=True)
    assert (
        result["committed"] == result["pending"] == [str(i) for i in range(1, 9)]
        and not result["drafts"]
        and not result["extract"]
    )
    assert simulate(base, root, list(range(1, 9)), [], 2, number=2)["audit"]["status"] == "clean"
    cli(base, root, "build_book")
    assert not cli(base, root, "scan_sources", "--status")["audit"].get("review_chapters")
    result["repeated_after_review"] = False
    write(out / "upgrade.json", result)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bookkit", type=Path, help="Unpacked revised 2.1.2 folder containing plugins/")
    ap.add_argument("--old", type=Path, help="Unpacked 2.1.1 or 2.1.2 folder for the upgrade test")
    ap.add_argument("--browser", action="store_true", help="Needs Playwright and BOOK_KIT_BROWSER path")
    ap.add_argument("--out", type=Path, help="New folder for JSON output and generated test books")
    a = ap.parse_args()
    if a.out:
        target = a.out.resolve()
        target.mkdir(parents=True, exist_ok=False)
    else:
        target = Path(tempfile.mkdtemp(prefix="bk-subjects-"))
    print("Test output", target, flush=True)
    b = a.bookkit.resolve()
    run_checks(b, target)
    moves(b, target)
    if a.old:
        upgrade(b, a.old.resolve(), target)
    if a.browser:
        browser_checks(b, target)
        reuse(b, target)
