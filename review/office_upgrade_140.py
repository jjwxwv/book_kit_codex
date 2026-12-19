"""Compare v1.3.0 and v1.4.0 Office conversion and recovery using the two release ZIPs."""
from pathlib import Path
import subprocess, json, sys, tempfile, zipfile, hashlib

def check():
    summary = {}
    with tempfile.TemporaryDirectory(prefix="book-kit-office-") as name:
        work = Path(name)
        root = work / "บทเรียน"
        root.mkdir()
        for version in ["1.3.0", "1.4.0"]:
            with zipfile.ZipFile(f"book-kit-codex-{version}.zip") as z:
                z.extractall(work / version)

        def call(script, *args, code=0):
            path = work / version / "plugins/book-kit/scripts" / (script + ".py")
            p = subprocess.run([sys.executable, "-B", "-X", "utf8", path, *args, "--root", root],
                               capture_output=True, text=True, encoding="utf-8")
            assert p.returncode == code, (p.stdout, p.stderr)
            return json.loads(p.stdout)

        def notes(scan):
            for item in scan["extract"]:
                path = root / item["extraction"]
                path.parent.mkdir(parents=True, exist_ok=True)
                text = (root / item["read"]).read_text(encoding="utf-8")
                units = []
                if "slides" in item:
                    for n in range(1, item["slides"]+1):
                        content = " ".join(text.split(f"## Slide {n}", 1)[1].split("## Slide", 1)[0].split())
                        units.append(f"## U{n} [s.{n}] (important) Slide\n- teaches: {content}")
                else:
                    content = " ".join(text.splitlines()[3:]).strip()
                    units.append(f"## U1 [l.1-{item['lines']}] (important) Equation\n- teaches: {content}")
                path.write_text(f"---\nsource: {item['path']}\nchapter: {item['chapter']}\nread_id: {item['read_id']}\n---\n# Units\n"
                                + "\n".join(units) + "\n", encoding="utf-8")

        version = "1.3.0"
        call("init_project","--title","การทดสอบข้ามรุ่น")
        sources = root / "sources"
        with zipfile.ZipFile(work/version/"tests/fixtures/office/deck.pptx") as deck, zipfile.ZipFile(sources/"1 สไลด์.pptx","w") as z:
            for n in deck.namelist():
                data = deck.read(n)
                if n == "ppt/slides/slide3.xml":
                    data = data.replace(b"<a:t>10</a:t>", b"<a:t>-10</a:t>", 1)
                z.writestr(n, data)
        with zipfile.ZipFile(work/version/"tests/fixtures/office/notes.docx") as doc, zipfile.ZipFile(sources/"2 ชี้กำลัง.docx","w") as z:
            for n in doc.namelist():
                data = doc.read(n)
                if n == "word/document.xml":
                    data = data.replace(b"<w:body>", b'<w:body><w:p><w:r><w:t>10</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r><w:r><w:t> = 100</w:t></w:r></w:p>')
                z.writestr(n, data)
        def hashes():
            return {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sources.glob("*.*x")}
        before=hashes()
        assert len(before)==2
        def read_notes():
            return "\n".join(f.read_text(encoding="utf-8") for f in (root/".book-state/extractions").rglob("*.md"))
        call("extract_office","--all")
        notes(call("scan_sources","--status"))
        call("sync_state","--stamp")
        old = read_notes()
        assert "102 = 100" in old and "| A | 10 |" in old
        summary["v130"] = ["102 = 100", "| A | 10 |"]
        version = "1.4.0"
        sc = call("scan_sources","--status")
        summary["refresh"]=sc["office"]["refresh"]
        assert len(summary["refresh"])==2
        call("extract_office","--all")
        sc = call("scan_sources","--status")
        summary["reasons"]=[job["reason"] for job in sc["extract"]]
        assert summary["reasons"]==["office_recovered"]*2
        blocked=call("sync_state","--stamp",code=1)
        summary["blocked"]=[i["code"] for i in blocked["problems"]]
        assert "office.recovered" in summary["blocked"]
        notes(sc)
        call("sync_state","--stamp")
        fixed = read_notes()
        assert "10² = 100" in fixed and "| A | -10 |" in fixed and not call("scan_sources","--status")["extract"]
        summary["v140"]=["10² = 100","| A | -10 |"]
        assert before==hashes()
        summary["unchanged_sources"]=len(before)
    return summary

if __name__=="__main__":
    print(json.dumps(check(),ensure_ascii=False,indent=2))
