"""Exercise Book Kit 1.2.0 under temporary workspaces. Run from the extracted package root."""
import json
import sys
import shutil
import statistics
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path('tests').resolve()))
import run_tests as t

out = {}
def project(name):
    root = t.project(name)
    assert t.build(root)[0] == 0
    assert t.validate(root)[0] == 0
    return root

def result(root):
    _, v = t.validate(root)
    return {k:v.get(k) for k in ("status","problemCodes","warningCodes")}

def store(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')

def parts(root, n=1, reads=None):
    d=Path(root,'.book-state/audits')
    tag=t.scan(root)["audit"]["review_id"]
    assert tag
    for i in ['1','2','3','4','cross']:
        part='cross' if i=='cross' else 'ch-'+i
        body=dict(review_id=tag,mode='cross' if i=='cross' else 'chapter',level=2,findings=[])
        if i!='cross':
            body.update(chapter=i)
        if reads and i in reads:
            body.update(sourceReads=reads[i])
        store(d/f'audit-{n}.part-{part}.json',body)

def merge(root):
    rc, z=t.sync(root,'--merge-audit','--mode','full','--expect','1','2','3','4','cross')
    return dict(exit=rc,status=z.get('audit',{}).get('status'), flags=t.codes(z))

def new_line_source(root, content):
    rel='sources/ch5/5 ข้อมูลใหม่.md'
    t.write(Path(root,rel),content)
    entry=next(x for x in t.scan(root)['extract'] if x['path']==rel)
    return entry

def run():
    root=project('new-chapter')
    x=new_line_source(root,"ค่าผิดปกติอาจกระทบค่าเฉลี่ย\n")
    note=Path(root,x['extraction'])
    note.parent.mkdir(parents=True,exist_ok=True)
    note.write_text(f"""---
source: {x['path']}
chapter: "5"
read_id: {x['read_id']}
---
# Units
## U1 [l.1] (important) ค่าผิดปกติ
- teaches: ค่าผิดปกติอาจกระทบค่าเฉลี่ย
- visual: none
""",encoding="utf-8")
    rc,st=t.sync(root,'--stamp')
    assert rc==0, st
    t.set_config(root,title="Updated edition with chapter 5")
    before=Path(t.page(root,'index.html')).read_bytes()
    out['new_chapter']={'stamp_exit':rc,'check_exit':t.build(root,'--check')[0],'build_exit':t.build(root)[0],
        'changed_output':Path(t.page(root,'index.html')).read_bytes()!=before,
        'chapter5_exists':Path(t.page(root,'ch-5.html')).is_file(),'validation':result(root),
        'plan_guard':t.codes(t.sync(root,'--plan')[1])}

    root=project('late-validation')
    assert t.sync(root,'--plan')[0]==0
    last_good=Path(t.page(root,'ch-2.html')).read_bytes()
    draft=Path(t.draft(root,'2'))
    body=t.read(draft)
    a=body.index('<h3 id="sec-2-2-1">')
    b=body.index('<h3 id="sec-2-2-2">')
    t.write(draft,body[:a]+body[b:])
    out['missing_section']={'check_exit':t.build(root,'--check')[0],'build_exit':t.build(root)[0],
        'old_page_preserved':Path(t.page(root,'ch-2.html')).read_bytes()==last_good,'validation':result(root)}

    root=project('mid-review')
    parts(root)
    src=Path(root,'sources/ch2/2.1 central.md')
    t.write(src,t.read(src).replace('point 1','different data'))
    out['during_audit']={'merge':merge(root),'stale':t.scan(root)['audit'].get('stale'),
                        'extraction_queue':len(t.scan(root)['extract']),'validation':result(root)}
    root=project('after-approval')
    rc,p=t.audit_with_finding(root)
    assert t.approve(root)[0]==0
    draft=Path(t.draft(root,'2'))
    t.write(draft,t.read(draft).replace('ผลรวมของข้อมูลทุกค่าหารด้วยจำนวนข้อมูล','ผลรวมของข้อมูลทุกค่าหารด้วยจำนวนข้อมูล โดยต้องมีข้อมูลอย่างน้อยหนึ่งค่า',1))
    assert t.build(root)[0]==0 and t.validate(root)[0]==0
    tag=t.scan(root)["audit"]["review_id"]
    assert tag
    src=Path(root,'sources/ch2/2.1 central.md')
    t.write(src,t.read(src).replace('point 1','different data'))
    was_stale=t.scan(root)['audit']['approval'].get('stale')
    check_part=Path(root,'.book-state/audits/audit-1.part-recheck.json')
    store(check_part,dict(review_id=tag,results=[dict(id="F1",resolution="fixed")]))
    rc,z=t.sync(root,"--merge-audit")
    out['during_recheck']=dict(before_stale=was_stale, recheck_exit=rc, status=z.get('audit',{}).get('status'),
        flags=t.codes(z),after_stale=t.scan(root)['audit']['approval'].get('stale'), validation=result(root))
    
    root=project("duplicate-verdict")
    t.audit_with_finding(root)
    assert t.approve(root)[0]==0
    store(Path(root,'.book-state/audits/audit-1.part-recheck.json'),dict(review_id=t.scan(root)["audit"]["review_id"],mode="recheck",results=[
        dict(id='F1',resolution='still_open'),dict(id='F1',resolution='fixed')]))
    rc,z=t.sync(root,'--merge-audit')
    out['contradictory_verdict']=dict(exit=rc,flags=t.codes(z),audit=z.get('audit'),warnings=t.codes(z,'warnings'))

    root=project("selected-budget")
    t.set_config(root,raw={'audit':{'max_source_spot_checks':1}})
    budgets=t.scan(root)['audit']['spot_checks']
    low=next(k for k,v in budgets.items() if v==0)
    parts(root,reads={low:[dict(file='one',loc='l.1',why='sample')]})
    out['budget']=dict(allocations=budgets,actual={low:1},merge=merge(root))
    root=project("reference-switch")
    t.audit_with_finding(root)
    d=Path(root,'.book-state/audits')
    tag=t.scan(root)["audit"]["review_id"]
    store(d/'audit-2.part-ch-2.json',dict(review_id=tag,mode='chapter',chapter='2',level=2,findings=[]))
    store(d/'audit-2.part-cross.json',dict(review_id=tag,mode='cross',level=2,findings=[],prior=[dict(id='F1',resolution='fixed')]))
    rc,z=t.sync(root,'--merge-audit','--mode','scope','--expect','2','cross')
    out['prior_origin']=dict(exit=rc,flags=t.codes(z),verdict_from="cross",finding_from="ch-2",status=z.get('audit',{}).get('status'),closed=z.get('audit',{}).get('closed_prior'))

    root=project('keep')
    src=Path(root,'sources/ch2/2.1 central.md')
    t.sync(root,'--plan')
    t.write(src,t.read(src).replace('point 4','different data'))
    item=next(x for x in t.scan(root)['extract'] if 'central.md' in x['path'])
    out['incremental']=dict(keep=len(item.get('keep',[])),ranges=item.get('read_ranges'))
    root=project('docx')
    src='sources/ch5/5 ตัวอย่าง.docx'
    t.tiny_docx(str(Path(root,src)),''.join(f'<w:p><w:r><w:t>{x}</w:t></w:r></w:p>' for x in ["นิยาม", "ข้อยกเว้น", "ตัวอย่าง"]))
    assert t.run("extract_office.py","--all",root=root).returncode==0
    item=next(x for x in t.scan(root)['extract'] if x['path']==src)
    body=Path(root,item['read']).read_text(encoding='utf-8').splitlines()
    nums=[body.index(q)+1 for q in ["นิยาม", "ข้อยกเว้น", "ตัวอย่าง"]]
    rel=item['extraction'].split('extractions/')[1]
    t.line_extraction(root,rel,src,[f'l.1-{nums[0]}',f'l.{nums[-1]}'],"5")
    rc,z=t.sync(root,'--stamp')
    out['office_gap']=dict(text_lines=nums,exit=rc,flags=t.codes(z))
    root=project('slides')
    src='sources/ch5/5 slides.pptx'
    Path(root,src).parent.mkdir(exist_ok=True)
    shutil.copyfile(Path('tests/fixtures/office/deck.pptx'),Path(root,src))
    assert t.run("extract_office.py","--all",root=root).returncode==0
    item=next(x for x in t.scan(root)['extract'] if x['path']==src)
    body=Path(root,item['read']).read_text(encoding='utf-8')
    rel=item['extraction'].split('extractions/')[1]
    t.line_extraction(root,rel,src,['s.1','s.3','s.4'],"5")
    rc,z=t.sync(root,'--stamp')
    out['slide_gap']=dict(slides=item['slides'],slide2_has_content='Sample variance' in body,exit=rc,flags=t.codes(z),warnings=t.codes(z,'warnings'),extract_count=len(t.scan(root)['extract']))
    root=project("pdf-gap")
    src='sources/ch5/5 slides.pdf'
    t.tiny_pdf(str(Path(root,src)),4)
    item=next(x for x in t.scan(root)['extract'] if x['path']==src)
    rel=item['extraction'].split('extractions/')[1]
    t.line_extraction(root,rel,src,['p.1','p.3','p.4'],"5")
    rc,z=t.sync(root,'--stamp')
    out['pdf_gap']=dict(pages=item['pages'],exit=rc,flags=t.codes(z),warnings=t.codes(z,'warnings'),extract_count=len(t.scan(root)['extract']))
    out['preview_math']={'mean':statistics.mean([6,7,7,8,22]),'median':statistics.median([6,7,7,8,22]),'mode':statistics.mode([6,7,7,8,22]),
        'quartiles':statistics.quantiles([2,4,5,7,8,9,12],n=4)}
try:
    run()
    assert out["new_chapter"]["build_exit"] == out["new_chapter"]["check_exit"] == 1
    assert not out["new_chapter"]["changed_output"]
    assert out["missing_section"]["old_page_preserved"]
    assert out["during_audit"]["merge"]["flags"] == out["during_recheck"]["flags"] == ["audit.stale"]
    assert out["during_recheck"]["after_stale"]
    assert out["contradictory_verdict"]["flags"] == ["audit.scope"]
    assert out["prior_origin"]["flags"] == ["audit.prior"]
    assert out["budget"]["merge"]["status"] == "pending_approval"
    assert all(out[k]["exit"] == 1 and "extraction.locator_gap" in out[k]["flags"]
               for k in ("office_gap","slide_gap","pdf_gap"))
    assert out["slide_gap"]["extract_count"] == out["pdf_gap"]["extract_count"] == 1
    print(json.dumps(out,ensure_ascii=False,indent=2))
finally:
    shutil.rmtree(t.TMP)
