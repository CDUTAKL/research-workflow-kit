"""Optional, separately audited native groups for unwanted CJK/ASCII spacing."""
import argparse
from copy import deepcopy
import json
from hashlib import sha256
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from types import SimpleNamespace

from PIL import Image
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
import pymupdf as fitz

from editable_pptx import export
from pptx_checks import (WIDTH, HEIGHT, REPLICATE_LIMIT, inspect_frame, require_unique_ids,
                         save_crops, reference_frame)
from pptx_control import origins
from pptx_evidence import digest, verify_sources, verify_native, deck_key
from pptx_labels import CJK, text_sites
from pptx_mixed import office_faces, font_tracking
from pptx_refine import overlap
from pptx_registered import office_verifier


def pieces(text):
    """只按中西文系统的交界分词。保留词内部的连字符、小数点和数字，拒绝逐字拆散。"""
    if not 3<=len(text)<=48:
        return []
    cuts = [0]+[i for i in range(1,len(text))
                if bool(CJK.fullmatch(text[i]))!=bool(CJK.fullmatch(text[i-1]))]+[len(text)]
    if not 3<=len(cuts)<=7:
        return []
    result = list(zip(cuts,cuts[1:]))
    for a,b in result:
        part = text[a:b]
        if not (all(CJK.fullmatch(c) for c in part) or re.fullmatch(r'[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*',part)):
            return []
    return result if any(j-i>1 for i,j in result) else []


def plan(label,glyphs,unit):
    """直接量首轮 PDF 的相邻字边界。只有确实加宽的整词交界才可分组。"""
    text = label['text']
    cuts = pieces(text)
    if (not cuts or label['angle'] or len(label['runs'])!=1 or
            label['runs'][0]['shift'] or ''.join(q['c'] for q in glyphs)!=text):
        return
    run = label['runs'][0]
    em = run['size']/unit
    if not 12<=em<=110 or run['italic']:
        return
    # 每处交界都需要证据。字号以 1920×1080 画布的像素为单位，不能用固定像素阈值。
    gaps = [glyphs[i]['x']-glyphs[i-1]['box'][2] for i,_ in cuts[1:]]
    if not all(.12*em<=v<=.33*em for v in gaps):
        return
    if max(c['y'] for c in glyphs)-min(c['y'] for c in glyphs)>.08*em:
        return
    faces = office_faces(run['family'])
    items = []
    for i,j in cuts:
        token = text[i:j]
        family = faces[int(bool(CJK.fullmatch(token[0])))]
        adjustment = font_tracking(family,run.get('sourceSize'),run['bold'],run['italic'])
        tracking = em*(adjustment or 0)
        # 字距包括末字相对于下一个词组的偏移。词内用 OOXML 字距，词间用组内坐标。
        width = glyphs[j-1]['box'][2]-glyphs[i]['x']+len(token)*tracking
        if not .08*em<=width<=1.45*len(token)*em or abs(tracking)>2:
            return
        items.append(dict(text=token,width=width,tracking=round(tracking*unit/127)))
    x,y = (v/unit for v in label['anchor'])
    x -= sum(p['width'] for p in items)*{'start':0,'end':1,'middle':.5}[label['align']]
    if x<0 or x+sum(p['width'] for p in items)>WIDTH:
        return
    return dict(parts=items,left=x,dy=y-median(g['y'] for g in glyphs),gaps=gaps,
                fonts=[g['font'] for g in glyphs])


def group(shapes,old,original,proposal,unit,first_id):
    """组合沿用原 ID 和图层。每个词组仍是原生可编辑的文本框，字体样式取自源稿。"""
    x = proposal['left']
    members = []
    for i,part in enumerate(proposal['parts']):
        node = deepcopy(original._element)
        node.find(qn('p:nvSpPr')).find(qn('p:cNvPr')).set('id',str(first_id+i))
        shapes._spTree.insert_element_before(node,'p:extLst')
        child = shapes[-1]
        child.left = round(x*unit)
        child.width = round(part['width']*unit)
        child.top = original.top+round(proposal['dy']*unit)
        para = child.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT
        run, = para.runs
        run.text = child.name = part['text']
        run._r.rPr.set('spc',str(part['tracking']))
        members.append(child)
        x += part['width']
    result = shapes.add_group_shape(members)
    result.name = old.name
    node = result._element
    node.find(qn('p:nvGrpSpPr')).find(qn('p:cNvPr')).set('id',str(old.shape_id))
    old._element.getparent().replace(old._element,node)
    proposal['nativeSha256'] = sha256(node.xml.encode('utf8')).hexdigest()
    return first_id+len(members)


def build(deck,first,manifest,qa,pdf):
    """仅以末轮未通过且无其他疑点的水平单行框为候选，所有旧稿单独保留。"""
    plans = []
    unit = deck.slide_width/WIDTH
    for n,(slide,source,entry,page) in enumerate(zip(deck.slides,first.slides,manifest,pdf,strict=True)):
        require_unique_ids(slide,n+1)
        sid = 1+max(int(v.get('id')) for v in slide.shapes._spTree.xpath('.//p:cNvPr'))
        origin = {s.shape_id:s for s in source.shapes}
        labels = {k['shape']:k for k in entry['labels']}
        first_checks = qa['rounds'][0]['pages'][n]['checks']
        before = {s['shape']:s for s in first_checks if s['kind']=='text'}
        missing = [r for r in qa['rounds'][-1]['pages'][n]['checks'] if r['kind']=='text']
        positions = origins(page,first_checks)
        plans.append({})
        by_id = {s.shape_id:s for s in slide.shapes}
        for row in missing:
            ident = row['shape']
            ref = before[ident]
            if (row['passed'] or row.get('evidence')!='matched' or ref.get('evidence')!='matched'
                    or row['box']!=ref['box'] or row['sourceText']!=labels[ident]['text']
                    or by_id[ident].text!=row['sourceText']
                    or any(s['shape']!=ident and overlap(s['box'],row['box']) for s in missing)):
                continue
            proposed = plan(labels[ident],positions.get(ref['id'],()),unit)
            if not proposed:
                continue
            if (not origin[ident]._element.xpath('./p:spPr/a:noFill')
                    or origin[ident].rotation or by_id[ident].rotation):
                continue
            sid = group(slide.shapes,by_id[ident],origin[ident],proposed,unit,sid)
            plans[-1][ident] = proposed
        require_unique_ids(slide,n+1)
    return plans


def contents(shape,proposal):
    """核对重开的每个真实子对象。组名和替代文字都不能证明它仍可编辑。"""
    children = list(shape.shapes)
    words = []
    for child,expected in zip(children,proposal['parts'],strict=True):
        if (not child.has_text_frame or child.rotation or len(child.text_frame.paragraphs)!=1
                or len(child.text_frame.paragraphs[0].runs)!=1 or child.text!=expected['text']):
            raise ValueError('Missing, reordered or non-editable phrase')
        words.append(child.text)
    if sha256(shape._element.xml.encode('utf8')).hexdigest()!=proposal.get('nativeSha256'):
        raise ValueError('Native word group style or layout changed after calibration')
    return ''.join(words)


def audit(ppt,baseline,manifest,qa,plans,folder):
    """末轮 PPTX、组合稿和组合稿正式 PDF 三方核对，逐字及逐框复用原生标准。"""
    deck = Presentation(ppt)
    unit = deck.slide_width/WIDTH
    pages = []
    with fitz.open(ppt.with_suffix('.pdf')) as doc:
        for n,(slide,former,entry,page,proposals) in enumerate(
                zip(deck.slides,baseline.slides,manifest,doc,plans,strict=True)):
            require_unique_ids(slide,n+1)
            read = []
            for obj,prior in zip(slide.shapes,former.shapes,strict=True):
                k = obj.shape_id
                if k!=prior.shape_id:
                    raise ValueError('Changed shape order')
                if k not in proposals:
                    if obj._element.xml!=prior._element.xml:
                        raise ValueError('Unrelated shape was changed')
                    read.append(obj)
                else:
                    text = contents(obj,proposals[k])
                    if obj.rotation or text!=prior.text:
                        raise ValueError('Changed label or direction')
                    read.append(SimpleNamespace(text=text,shape_id=k,rotation=obj.rotation))
            labels = entry['labels']
            sites = text_sites(labels,SimpleNamespace(shapes=read),page,unit,(WIDTH,HEIGHT),
                               verify_named=office_verifier(page,labels))
            reference = entry['reference']
            a = reference_frame(reference,entry['aspect'])
            scale = WIDTH/page.rect.width
            if abs(page.rect.width/page.rect.height-WIDTH/HEIGHT)>.001:
                raise ValueError('Changed PDF size')
            pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale))
            b = Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))
            result = inspect_frame(a,b,reference,entry['endpoints'],unit,
                                   wires=entry['wires'],curves=entry['curves'],text=sites)
            original = qa['rounds'][-1]['pages'][n]
            changes = []
            measured = origins(page,result['checks'])
            for old,new in zip(original['checks'],result['checks'],strict=True):
                if (old['limit']!=REPLICATE_LIMIT or
                        any(old.get(k)!=new.get(k) for k in ('box','id','kind','sourceText'))):
                    raise ValueError('The original source regions changed')
                if old['passed'] and not new['passed']:
                    changes.append(new['id'])
                if old['error'] is not None and (new['error'] is None or new['error']>old['error']):
                    changes.append(new['id'])
                if new.get('shape') in proposals and new['kind']=='text':
                    props = proposals[new['shape']]
                    fonts = [v['font'] for v in measured.get(new['id'],[])]
                    if (new.get('evidence')!='matched' or fonts!=props['fonts'] or old['error'] is None
                            or new['error'] is None or new['error']>=old['error']):
                        changes.append(new['id'])
            result.update(source=entry['source'],groups=sorted(proposals),regressions=sorted(set(changes)))
            pages.append(result)
            if folder is not None:
                save_crops(a,b,result['checks'],folder/'crops',n+1)
    return pages



def edit_trial(ppt,plans,scratch):
    """按每个组合选择一个成员写入临时文字，重开后检查邻词。绝不改动交付目录里的文件。"""
    deck = Presentation(ppt)
    expected = {}
    for n,(slide,items) in enumerate(zip(deck.slides,plans,strict=True)):
        for shape in slide.shapes:
            if shape.shape_id in items:
                children = list(shape.shapes)
                first, = children[0].text_frame.paragraphs[0].runs
                first.text += 'X'
                expected[n,shape.shape_id] = [child.text for child in children]
    if len(expected)!=sum(map(len,plans)):
        raise ValueError('Missing word group before edit trial')
    deck.save(scratch)
    for n,slide in enumerate(Presentation(scratch).slides):
        for shape in slide.shapes:
            key = n,shape.shape_id
            if key in expected and expected.pop(key)!=[word.text for word in shape.shapes]:
                raise ValueError('Editing one word disturbed another word')
    if expected:
        raise ValueError('Word group missing after edit')


def improved(before,after):
    """不接受以一处损失换整页均差下降。逐框核对后只用实际导出的整套文件。"""
    any_gain = False
    for a,b in zip(before,after,strict=True):
        if b['regressions']:
            return False
        for u,v in zip(a['checks'],b['checks'],strict=True):
            if (u['passed'] and not v['passed']) or u['box']!=v['box'] or u['id']!=v['id']:
                return False
            if u['error'] is not None:
                if v['error'] is None or v['error']>u['error']:
                    return False
                any_gain |= v['error']<u['error']
    return any_gain


def refine_words(ppt,pages,plans,manifest,scratch,render):
    """最多一次光学试排。如果回退了部分词组，再整套重导一次，绝不拼接两轮分数。"""
    from pptx_phrase_ink import adjust
    if any(row['regressions'] for row in pages):
        return
    deck = Presentation(ppt)
    alt = deepcopy(plans)
    edits = adjust(ppt,deck,pages,manifest,alt)
    if not edits:
        return
    trial = scratch/'optical.pptx'
    current = render(deck,trial,alt)
    revert = []
    for n,k in edits:
        def row(items):
            return next(c for c in items[n]['checks'] if c.get('shape')==k and c['kind']=='text')
        before,after = row(pages),row(current)
        if (after['id'] in current[n]['regressions'] or after['error'] is None
                or before['error'] is None or after['error']>=before['error']):
            revert.append((n,k))
    if len(revert)==len(edits):
        return
    if revert:
        prev = Presentation(ppt)
        for n,k in revert:
            old = next(s for s in prev.slides[n].shapes if s.shape_id==k)
            node = next(s._element for s in deck.slides[n].shapes if s.shape_id==k)
            node.getparent().replace(node,deepcopy(old._element))
            alt[n][k] = plans[n][k]
        trial = scratch/'restored.pptx'
        current = render(deck,trial,alt)
    if improved(pages,current):
        return trial,alt


def run(report,folder,sources):
    """单独输出诊断件。用户可决定是否接受词组编辑方式，绝不覆盖原稿或自动选版。"""
    qa = json.loads(report.read_text(encoding='utf8'))
    report_sha = digest(report)
    if (report.name!='qa.json' or qa.get('renderer')!='LibreOffice' or qa.get('fontWarnings')
            or qa.get('errors') or qa.get('selected') or qa.get('symbolVerification')):
        raise ValueError('Require an unselected, completed native review with explicit fonts')
    verify_sources(qa['inputSha256'],sources,pages=qa['rounds'][-1]['pages'])
    if not qa.get('rounds') or qa['rounds'][0]['round']!=1:
        raise ValueError('Missing initial slide geometry')
    for step in (qa['rounds'][0],qa['rounds'][-1]):
        verify_native(report.parent,step)
    path = report.parent/f"round{int(qa['rounds'][-1]['round'])}.pptx"

    with tempfile.TemporaryDirectory() as temp:
        replay = Path(temp)/'initial.pptx'
        manifest = export(sources,replay,libreoffice=True)
        if deck_key(replay)!=qa['rounds'][0]['candidateKey']:
            raise ValueError('Original presentation cannot be reproduced')
        first = Presentation(replay)
        candidate = Presentation(path)
        with fitz.open(report.parent/'round1.pdf') as doc:
            plans = build(candidate,first,manifest,qa,doc)
        if not any(plans):
            print('No suitable unspaced labels. Existing results unchanged.')
            return None
        folder = folder.resolve()
        folder.mkdir(parents=True,exist_ok=False)
        scratch = Path(temp)
        profile = (scratch/'profile').as_uri()

        def render(deck,target,moves):
            deck.save(target)
            edit_trial(target,moves,scratch/'edit.pptx')
            subprocess.run(['soffice','-env:UserInstallation='+profile,'--headless','--convert-to','pdf',
                            '--outdir',str(scratch),str(target)],timeout=240,check=True)
            return audit(target,Presentation(path),manifest,qa,moves,None)

        first_group = scratch/'initial-groups.pptx'
        base = render(candidate,first_group,plans)
        better = refine_words(first_group,base,plans,manifest,scratch,render)
        chosen,plans = better or (first_group,plans)
        ppt = folder/'phrase-review.pptx'
        for ext in ('.pptx','.pdf'):
            ppt.with_suffix(ext).write_bytes(chosen.with_suffix(ext).read_bytes())
        pages = audit(ppt,Presentation(path),manifest,qa,plans,folder)
        if better and not improved(base,pages):
            raise ValueError('Final group export could not reproduce measured improvement')
        verify_sources(qa['inputSha256'],sources,pages=qa['rounds'][-1]['pages'])
        if digest(report)!=report_sha:
            raise ValueError('Baseline QA changed during review')
        verify_native(report.parent,qa['rounds'][-1])
        result = dict(diagnosticOnly=True,selected=None,baseline=report_sha,
                      pptx=digest(ppt),pdf=digest(ppt.with_suffix('.pdf')),
                      groups=sum(map(len,plans)),plans=plans,pages=pages,
                      nonRegressing=not any(p['regressions'] for p in pages))
        (folder/'phrases.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,
                                                     indent=2)+'\n',encoding='utf8')
        return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('review',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('sources',nargs='+',type=Path)
    args = parser.parse_args()
    result = run(args.review,args.output,args.sources)
    if result:
        print('Native groups:',result['groups'],'No regressions:',result['nonRegressing'])
        if not result['nonRegressing'] or not all(p['passed'] for p in result['pages']):
            raise SystemExit('Diagnostic only. Review phrases.json and the new PDF.')
