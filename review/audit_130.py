"""Independent probes for Book Kit 1.3.0. Run from a fresh ZIP extraction with --browser for Edge."""
from pathlib import Path
import contextlib, io, json, os, re, shutil, sys, html
sys.path.insert(0,str(Path("tests").resolve()))
import run_tests as t, check_thai
out={}
def project(name,level=2):
    root=t.project(name,level)
    assert t.sync(root,"--plan")[0]==0
    assert t.build(root)[0]==t.validate(root)[0]==0
    return root

def check(root):
    rc,z=t.build(root)
    vc,v=t.validate(root)
    return dict(build=rc,errors=t.codes(z,"errors"),validation=vc,problems=t.codes(v),warnings=t.codes(v,"warnings"))

def audit(root,labels,level=2,mode="scope"):
    a=t.scan(root)["audit"]
    assert a["review_id"]
    for label in labels:
        part=dict(review_id=a["review_id"],level=level,findings=[],mode="cross" if label=="cross" else "chapter")
        if label!="cross": part.update(chapter=label[3:])
        path=Path(root,f".book-state/audits/audit-{a['next']}.part-{label}.json")
        t.write(path,json.dumps(part))
    rc,z=t.sync(root,"--merge-audit","--mode",mode,"--expect",*[x.removeprefix("ch-") for x in labels])
    f=Path(root,f".book-state/audits/audit-{a['next']}.json")
    rep=json.loads(t.read(f)) if f.exists() else {}
    return dict(submitted=labels,submitted_level=level,exit=rc,errors=t.codes(z),status=rep.get("status"),
        reported_level=rep.get("level"),scope=rep.get("scope"),summary=rep.get("summary"),stderr=z.get("_stderr","")[-240:])

def visible(text):
    return " ".join(html.unescape(re.sub(r"<[^>]*>","",text)).split())

def thai():
    root=Path(t.TMP,"wait")
    root.mkdir()
    with contextlib.redirect_stdout(io.StringIO()):
        check_thai.example(root)
    root=str(root)
    source=Path(root,"sources/1 เวลารอ.md")
    def update(text):
        return text.replace("30 นาที","40 นาที").replace("50 ÷ 5 = 10","60 ÷ 5 = 12").replace("50 ÷ 5 = <strong>10","60 ÷ 5 = <strong>12")
    t.write(source,update(t.read(source)))
    item,=t.scan(root)["extract"]
    notes=update(check_thai.NOTES.format(**item))
    t.write(Path(root,item["extraction"]),notes)
    assert t.sync(root,"--stamp")[0]==0
    plan=t.load_plan(root)
    plan["reextracted_reviewed"]=[item["extraction"].split("extractions/")[1]]
    t.save_plan(root,plan)
    rc,z=t.sync(root,"--plan")
    assert rc==0
    doc=t.draft(root,"1",1)
    original=t.read(doc)
    row=out["format_only"]=dict(assigned=z["write"],source=t.read(source).splitlines()[2],notes="60 ÷ 5 = 12" in notes,
        keep=item.get("keep"),read_ranges=item.get("read_ranges"),before=t.build(root)[0])
    t.edit(doc,"<strong>10 นาที</strong>","<strong><em>10 นาที</em></strong>")
    row.update(check(root))
    row.update(visible_unchanged=visible(original)==visible(t.read(doc)),queue=t.scan(root)["level"]["write_delta"],
               still_10="50 ÷ 5 = 10 นาที" in visible(t.read(t.page(root,"ch-1.html"))))
    t.write(doc,update(original))
    row["correction"]=check(root)
    row["corrected_12"]="60 ÷ 5 = 12 นาที" in visible(t.read(t.page(root,"ch-1.html")))

def evidence():
    labels=["ch-1","ch-2","ch-3","ch-4","cross"]
    root=project("audit-level")
    out["wrong_level_number"]=audit(root,labels,1,"full")
    out["wrong_level_text"]=audit(root,labels,"1","full")
    out["scope_chapter"]=audit(root,["ch-2"])
    out["scope_with_cross"]=audit(root,["ch-2","cross"])
    out["scope_cross"]=audit(root,["cross"])
    out["scope_cross"]["scan"]=t.scan(root)["audit"]
    root=project("briefs")
    brief=Path(root,".book-state/plan/slices/ch-2.json")
    previous=json.loads(t.read(brief))
    brief.unlink()
    out["missing_brief"]=dict(original_keys=sorted(previous),validation=t.validate(root)[0],outcome=audit(root,labels,2,"full"))
    root=project("gate")
    assert t.audit_with_finding(root)[0]==0
    code=t.scan(root)["audit"]["approval"]["code"]
    rc,z=t.sync(root,"--set-audit","approved","--confirm",code)
    out["approval_control"]=dict(exit_without_hook=rc,errors=t.codes(z),state=t.scan(root)["audit"]["status"])

def coverage():
    for level in (1,2):
        root=t.project("empty-merge"+str(level),level)
        plan=t.load_plan(root)
        sec=t.section(plan,"4.2")
        sec["merged"]=sec.pop("covers")
        sec["covers"]=[]
        t.save_plan(root,plan)
        path=t.draft(root,"4",level)
        h=t.read(path)
        i=h.index("</h2>",h.index('id="sec-4-2"'))+5
        j=h.index('<div class="callout summary"',i)
        t.write(path,h[:i]+"\n"+h[j:])
        rc,res=t.sync(root,"--plan")
        out[f"merged_only_L{level}"]=dict(plan=rc,plan_errors=t.codes(res),**check(root))
    root=t.project("overlap")
    plan=t.load_plan(root)
    t.section(plan,"2.1")["covers"].append("ext:ch2/2.1-central.md#U4-U5")
    t.save_plan(root,plan)
    rc,res=t.sync(root,"--plan")
    out["repeated_refs"]=dict(plan=rc,plan_errors=t.codes(res),**check(root))
    root=t.project("empty-note")
    ext=Path(t.extraction(root,"ch4/4-normal.md"))
    t.write(ext,re.sub(r"(?ms)^## U7 .*?(?=^# Key verbatim)","## U7 [l.9] (important)\n\n",re.sub(r"(?m)^sha256: .*\n","",t.read(ext))))
    rc,res=t.sync(root,"--stamp")
    out["empty_note"]=dict(stamp=rc,stamped=res.get("stamped"),stamp_errors=t.codes(res),plan=t.sync(root,"--plan")[0],**check(root))

def ui():
    root=project("blank-svg")
    path=t.draft(root,"3")
    t.write(path,re.sub(r'(<svg\b[^>]*>).*?</svg>',r'\1<path d=""/></svg>',t.read(path),flags=re.S))
    out["blank_svg"]=check(root)
    if "--browser" not in sys.argv: return
    from playwright.sync_api import sync_playwright
    url=Path(root,"book").resolve().as_uri()
    with sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=os.environ.get("BOOKKIT_BROWSER"))
        ctx=br.new_context(viewport={"width":1360,"height":880},reduced_motion="reduce",offline=True)
        pg=ctx.new_page()
        pg.goto(url+"/ch-3.html")
        out["blank_svg"]["bbox"]=pg.locator("#fig-3-3-a svg").evaluate("e=>[e.getBBox().width,e.getBBox().height]")
        ctx.clear_cookies()
        pg.evaluate("localStorage.clear()")
        pg.goto(url+"/ch-2.html")
        other=ctx.new_page()
        other.goto(url+"/ch-4.html")
        def scroll(page):
            page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
            page.wait_for_timeout(550)
        def read(page):
            return page.locator("#toc a.read").evaluate_all("links=>links.map(a=>a.hash)")
        scroll(pg)
        a=read(pg)
        scroll(other)
        b=read(other)
        pg.goto(url+"/index.html")
        pg.wait_for_timeout(350)
        saved=read(pg)
        out["two_tabs"]=dict(tab1=a,tab2=b,saved=saved,missing=sorted((set(a)|set(b))-set(saved)))
        br.close()


def office():
    import zipfile
    root=Path(t.TMP,"office")
    root.mkdir()
    assert t.run("init_project.py","--title","บททดสอบ",root=root).returncode==0
    deck="sources/1 ค่าเฉลี่ย.pptx"
    doc="sources/2 สูตร.docx"
    def make_deck(number):
        with zipfile.ZipFile(Path(t.FIX,"office","deck.pptx")) as src, zipfile.ZipFile(root/deck,"w") as dst:
            for k in src.namelist():
                data=src.read(k)
                if k=="ppt/slides/slide3.xml":
                    assert data.count(b"<a:t>10</a:t>")==2
                    data=data.replace(b"<a:t>10</a:t>",f"<a:t>{number}</a:t>".encode(),1)
                if k=="ppt/notesSlides/notesSlide1.xml":
                    data=data.replace(b"Stress that IQR ignores the tails.",b"-12.5 degrees")
                if k=="ppt/slides/slide1.xml":
                    data=data.replace("IQR = Q3 − Q1".encode(),b'10</a:t></a:r><a:r><a:rPr baseline="30000"/><a:t>2</a:t></a:r><a:r><a:t> = 100')
                dst.writestr(k,data)
    make_deck(-10)
    t.tiny_docx(root/doc,'<w:p><w:r><w:t>10</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r><w:r><w:t> = 100</w:t></w:r></w:p><w:p><w:r><w:t>x</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>1</w:t></w:r></w:p>')
    def convert():
        z=t.J(t.run("extract_office.py","--all",root=root))
        return {item["path"]:t.read(root/item["cache"]) for item in z["extracted"]}
    a=convert()
    vals=out["office"]=dict(source=dict(mean_A=-10,mean_B=10,notes="-12.5 degrees",ppt_formula="10² = 100",docx=["10² = 100","x₁"]),
        deck=[l for l in a[deck].splitlines() if l.startswith(("| ","> notes:")) or " = 100" in l],
        document=a[doc].splitlines()[1:])
    ent=next(e for e in t.scan(root)["extract"] if e["path"]==deck)
    t.write(root/ent["extraction"],"---\nsource: "+deck+"\nread_id: "+ent["read_id"]+'\nchapter: "1"\n---\n# Units\n'+"".join(f"## U{i} [s.{i}] (important) slide {i}\n- teaches: slide {i}\n" for i in range(1,5)))
    de=next(e for e in t.scan(root)["extract"] if e["path"]==doc)
    t.line_extraction(root,de["extraction"].split("extractions/")[1],doc,[f"l.1-{de['lines']}"],"2")
    rc,res=t.sync(root,"--stamp")
    vals["stamp"]=rc
    vals["stamp_errors"]=t.codes(res)
    make_deck(10)
    b=convert()
    vals["after_change_to_positive"]=dict(same_body=a[deck].splitlines()[1:]==b[deck].splitlines()[1:],
        scan=[{k:e.get(k) for k in ("reason","keep","read_ranges")} for e in t.scan(root)["extract"] if e["path"]==deck])

try:
    office()
    thai()
    evidence()
    coverage()
    ui()
finally:
    print(json.dumps(out,ensure_ascii=False,indent=2))
    shutil.rmtree(t.TMP)
