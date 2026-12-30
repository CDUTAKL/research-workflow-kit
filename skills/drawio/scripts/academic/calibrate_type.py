"""Calibrate editable text in aligned, single-page academic diagrams.

Use only trusted flat files. Reference geometry and all searches use PNG pixels.
No renderer-specific correction is ever copied to another renderer.
"""
import argparse
import copy
import json
import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


import cv2
import fitz
import numpy as np
from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement

CJK = re.compile(r'[一-鿿]')
LATIN = re.compile(r'[A-Za-z0-9]')
PARSER = ET.XMLParser(resolve_entities=False, no_network=True)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def tokens(text):
    # 独立公式、连字符编号与时刻保持原样，分隔时间段的长横线单独定位。
    if not (CJK.search(text) and LATIN.search(text)):
        return [text]
    return re.findall(r'[一-鿿（）。，、：]+|[A-Za-z0-9]+(?:[.:/-][A-Za-z0-9]+)*|[^\s]', text)


def read_gray(path):
    im = Image.open(path).convert('RGBA')
    bg = Image.new('RGB', im.size, 'white')
    bg.paste(im, mask=im.getchannel('A'))
    return np.asarray(bg.convert('L'))


def atlas(labels, scale):
    """用同一字体和字号测量整行及各片段的墨迹，避免按字符数平分。"""
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg')
    slots = []
    y = width = 0
    for a in labels:
        size = float(a.get('font-size'))
        for text in dict.fromkeys([a.text, *tokens(a.text)]):
            w = int((len(text) + 3) * size)
            h = int(size * 2.4)
            width = max(width, w)
            attrs = {k: v for k, v in a.attrib.items() if k.startswith('font-')}
            ET.SubElement(svg, 'text', x=str(size), y=str(y + size * 1.5),
                          **attrs).text = text
            slots.append((id(a), text, y, h, size))
            y += h
    svg.set('width', str(width))
    svg.set('height', str(y))
    require(width*y*scale**2 < 150_000_000, 'Font atlas too large')
    png = subprocess.run(['rsvg-convert', '-z', str(scale)], input=ET.tostring(svg),
                         stdout=subprocess.PIPE, timeout=90, check=True).stdout
    alpha = cv2.imdecode(np.frombuffer(png, np.uint8), -1)[:, :, 3]
    result = {}
    for key, text, y, h, size in slots:
        band = alpha[round(y*scale):round((y+h)*scale)]
        x, t, w, height = cv2.boundingRect((band > 50).astype('uint8'))
        require(w and height, 'No visible glyph: '+text)
        result[key, text] = (band[t:t+height, x:x+w].copy(), t-1.5*size*scale)
    return result


def locate(reference, template, cx, cy, radius, vertical):
    h, w = template.shape
    x0 = max(0, round(cx-w/2-radius))
    y0 = max(0, round(cy-h/2-vertical))
    roi = reference[y0:round(cy+h/2+vertical), x0:round(cx+w/2+radius)]
    if roi.shape[0] < h or roi.shape[1] < w or roi.std() < 2 or template.std() < 2:
        return None
    m = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
    # 同一个数字重复出现时优先选预期位置附近的峰值。
    yy, xx = np.indices(m.shape)
    dist = np.hypot(xx+x0+w/2-cx, yy+y0+h/2-cy)
    j, i = np.unravel_index((m-.065*dist/max(radius,1)).argmax(), m.shape)
    return int(x0+i), int(y0+j), float(m[j,i])


def measure(labels, ref, scale):
    # 独立正体数字可能对应原图的斜体 Unicode 上标，实测两种字形后择优。
    alternatives={}
    for i,a in enumerate(labels):
        if i and re.fullmatch('[0-9]',a.text) and float(a.get('y'))<float(labels[i-1].get('y')) and float(a.get('font-size'))<.87*float(labels[i-1].get('font-size')):
            alt=copy.deepcopy(labels[i-1])
            alt.text='⁰¹²³⁴⁵⁶⁷⁸⁹'[int(a.text)]
            alternatives[i]=alt
    italics={i:copy.deepcopy(labels[i]) for i in alternatives}
    for alt in italics.values():
        alt.set('font-style','italic')
    stamps = atlas(labels+list(alternatives.values())+list(italics.values()), scale)
    ink = 255-ref
    rows = []
    for i, a in enumerate(labels):
        text = a.text
        size = float(a.get('font-size'))
        em = size*scale
        glyph, offset = stamps[id(a), text]
        h, w = glyph.shape
        x = float(a.get('x'))*scale
        y = float(a.get('y'))*scale
        cx = x + {'start':.5,'middle':0,'end':-.5}[a.get('text-anchor','start')]*w
        contrast = ref if a.get('fill','').lower() in ('white','#ffffff','#fff') else ink
        hit = locate(contrast, glyph, cx, y+offset+h/2, .45*em, .22*em)
        require(hit is not None, 'Missing label: '+text)
        left, top, confidence = hit
        strings = tokens(text)
        kind = 'mixed' if len(strings)>1 else 'text'
        if kind=='text' and ('Math' in a.get('font-family','') or
            a.get('font-style')=='italic' or re.search('[⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]', text)):
            kind='formula'
        # 独立的正体下标可能是一个数字或 BCE 等缩写。
        if len(text)<=5 and rows and kind=='text':
            prev=rows[-1]
            if (prev['kind']=='formula' and size<=.86*prev['size'] and
                .08*em<abs(prev['y']-y)<1.1*em and 0<x-prev['x']<3*em):
                kind='script'
        alternate=False
        if kind=='script' and i in alternatives:
            alt=alternatives[i]
            stamp,_=stamps[id(alt),alt.text]
            hh,ww=stamp.shape
            hit=locate(contrast,stamp,cx,y+offset+h/2,.48*em,.42*em)
            if hit and hit[2]>confidence+.025:
                left,top,confidence=hit
                h,w=hh,ww
                alternate=True
        pad=round(.11*em)
        box=[max(0,left-pad),max(0,top-pad),min(ref.shape[1],left+w+pad),
             min(ref.shape[0],top+h+pad)]
        row=dict(index=i,text=text,x=x,y=y,size=size,kind=kind,box=box,parts=[],
                 confidence=round(confidence,3),face=a.get('font-family',''))
        if kind=='script':
            row['base']=i-1
            row['position']='sup' if y<prev['y'] else 'sub'
            row['alternate']=alternate
            if alternate:
                # 原字体可能只提供部分上标字符。比较实际形状，不能把同一行上标强制设成同一种斜度。
                it=stamps[id(italics[i]),text][0]
                def similarity(template):
                    patch=cv2.resize(template,(w,h))
                    return float(cv2.matchTemplate(patch,stamp,cv2.TM_CCOEFF_NORMED)[0,0])
                row['slanted']=similarity(it)>similarity(glyph)
                observed=it if row['slanted'] else glyph
                row['ratio']=round(float(np.clip(h/observed.shape[0],.84,1.13)),3)
        rows.append(row)
        if confidence<.68:
            row['review']='weak reference match'
            continue
        if kind=='mixed':
            weights=[stamps[id(a),t][0].shape[1] for t in strings]
            gap=(w-sum(weights))/(len(weights)-1)
            pos=left
            for t, width in zip(strings,weights):
                stamp, off=stamps[id(a),t]
                hh,ww=stamp.shape
                match=locate(contrast,stamp,pos+width/2,y+off+hh/2,.6*em,.20*em)
                if not match or match[2]<.68 or match[0]<left-2 or match[0]+ww>left+w+2 or (
                    row['parts'] and match[0]<row['parts'][-1]['box'][2]-2):
                    row['review']='ambiguous segment: '+t
                    row['parts']=[]
                    break
                u,v,score=match
                row['parts'].append(dict(text=t,box=[u,v,u+ww,v+hh],confidence=round(score,3)))
                pos+=width+gap
        else:
            row['parts']=[dict(text=text,box=[left,top,left+w,top+h])]
    return rows


def crop(a, box):
    x,y,u,v=box
    return a[y:v,x:u]


def bearing(text,em):
    # 全角括号的外侧留白较大。将墨迹中心换算为排版中心，防止括号压住相邻数字。
    return .32*em*(int(text.endswith('）'))-int(text.startswith('（')))


def shift(ref, actual, part, em, alternate=False):
    box=part['box']
    x,y,u,v=box
    radius=max(2,min(18,round((.36 if alternate else .20)*em)))
    if alternate:
        x,y=max(0,x-3),max(0,y-3)
        u,v=min(ref.shape[1],u+3),min(ref.shape[0],v+3)
        box=[x,y,u,v]
    hit=locate(actual,crop(ref,box),(x+u)/2,(y+v)/2,radius,radius)
    if not hit or hit[2]<(.47 if alternate else .63) or max(abs(x-hit[0]),abs(y-hit[1]))>=radius:
        return [0,0]
    return [x-hit[0],y-hit[1]]


def losses(ref, actual, rows):
    return [float(cv2.absdiff(crop(ref,r['box']),crop(actual,r['box'])).mean()) for r in rows]


def repair_ids(slide):
    ids=slide._element.xpath('.//p:cNvPr')
    if len({n.get('id') for n in ids})==len(ids):
        return
    require(not slide._element.xpath('.//a:stCxn|.//a:endCxn|.//p:timing'),
            'Cannot renumber referenced shape IDs')
    for i,node in enumerate(ids,1):
        node.set('id',str(i))


def native_labels(draw, deck):
    cells=[c for c in draw.iter('mxCell') if c.get('value')]
    shapes=[q for q in deck.slides[0].shapes if q.has_text_frame and q.text]
    return cells,shapes


def clone_text(c, h, i, j):
    cc=copy.deepcopy(c)
    cc.set('id',f"cal-{i}-{j}-{c.get('id')}")
    c.addprevious(cc)
    xml=copy.deepcopy(h._element)
    h._element.addprevious(xml)
    return cc,h._parent._shape_factory(xml)


def build(src, dest, rows, scale, plans):
    """从原始对象重新生成每轮候选，防止坐标误差逐轮累积。"""
    d=ET.parse(str(src.with_suffix('.drawio')),PARSER)
    p=Presentation(src.with_suffix('.pptx'))
    cells,shapes=native_labels(d,p)
    unit=p.slide_width/float(d.find('.//mxGraphModel').get('pageWidth'))
    for row,c,h in zip(rows,cells,shapes,strict=True):
        i=row['index']
        require(c.get('value')==h.text==row['text'],'Label order differs at '+str(i))
        parts=row['parts']
        if not parts:
            continue
        split=len(parts)>1
        size=row['size']
        for j,part in enumerate(parts):
            cc,q=clone_text(c,h,i,j) if split else (c,h)
            g=cc.find('mxGeometry')
            t=part['text']
            face=row['face'].split(',')[0].strip(" '\"")
            require(not any(c in face for c in (';','\n','\r','\\')), 'Invalid font family')
            for engine in ('draw','ppt'):
                plan=plans[engine][i]
                if plan is None:
                    continue
                dx,dy=plan[j][:2]
                if engine=='draw':
                    style=cc.get('style')
                    if face:
                        style=re.sub('fontFamily=[^;]*;',lambda _: 'fontFamily='+face+';',style)
                    if row.get('alternate'):
                        style=re.sub('fontStyle=[0-9]+;', 'fontStyle=2;' if row['slanted'] else 'fontStyle=0;',style)
                        style=re.sub('fontSize=[^;]+;',f"fontSize={size*row['ratio']};",style)
                    cc.set('style',style)
                    if split:
                        cc.set('value',t)
                        cc.set('style',re.sub('align=(left|right);','align=center;',cc.get('style')))
                        l,_,r,_=part['box']
                        w=max((r-l)/scale+.45*size,1.2*size)
                        g.set('width',str(w))
                        g.set('x',str((l+r)/(2*scale)+bearing(t,size)-w/2))
                    for key,delta in [('x',dx),('y',dy)]:
                        g.set(key,str(float(g.get(key))+delta/scale))
                else:
                    run=q.text_frame.paragraphs[0].runs[0]
                    if row.get('alternate'):
                        run.font.italic=row['slanted']
                        run.font.size=round(unit*size*row["ratio"])
                    if split:
                        q.name=t
                        run.text=t
                        run.font.size=round(unit*size)
                        if len(plan[j])==3:
                            # DrawingML spc 使用百分之一磅。只在可编辑文本段上设置。
                            props=run._r.get_or_add_rPr()
                            delta=round(plan[j][2]*unit/scale/127)
                            props.set('spc',str(int(props.get('spc','0'))+delta))
                        l,_,r,_=part['box']
                        q.width=round(unit*((r-l)/scale+1.15*size))
                        q.left=round(unit*((l+r)/(2*scale)+bearing(t,size))-q.width/2)
                        q.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
                    q.left+=round(unit*dx/scale)
                    q.top+=round(unit*dy/scale)
                    if face:
                        mapped={'PingFang SC':'苹方-简'}.get(face,face)
                        run.font.name=mapped
                        pr=run._r.get_or_add_rPr()
                        for tag in ('ea','cs'):
                            item=pr.find('{*}'+tag)
                            if item is None:
                                item=OxmlElement('a:'+tag)
                                pr.append(item)
                            item.set('typeface',mapped)
        if split:
            for obj,engine in [(c,'draw'),(h._element,'ppt')]:
                if plans[engine][i] is not None:
                    obj.getparent().remove(obj)
                else:
                    cur=obj
                    for _ in parts:
                        tmp=cur.getprevious()
                        tmp.getparent().remove(tmp)
    repair_ids(p.slides[0])
    dest.parent.mkdir(parents=True,exist_ok=True)
    d.write(str(dest.with_suffix('.drawio')),encoding='utf-8',xml_declaration=True)
    p.save(dest.with_suffix('.pptx'))


ENGINES = ('draw', 'ppt')


def render(stem, scale, ref):
    folder=stem.parent
    draw=folder/(stem.name+'-draw.png')
    ppt=folder/(stem.name+'-ppt.png')
    pdf=folder/(stem.name+'.pdf')
    require(not any(f.exists() for f in (draw,ppt,pdf)), 'Stale render in '+str(folder))
    print('Export',stem,flush=True)
    subprocess.run(['drawio','-x','-f','png','-s',str(scale),'-o',str(draw),
                    str(stem.with_suffix('.drawio'))],check=True,timeout=180)
    height,width=ref.shape
    with Image.open(draw) as im:
        extra=[im.width-width, im.height-height]
        require(all(0<=x<=2 for x in extra),'Unexpected draw.io bounds')
        trimmed=im.crop((0,0,width,height))
    trimmed.save(draw)
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['soffice','-env:UserInstallation='+Path(td).resolve().as_uri(),
                        '--headless','--convert-to','pdf','--outdir',str(folder),
                        str(stem.with_suffix('.pptx'))],check=True,timeout=150)
    with fitz.open(pdf) as doc:
        require(len(doc)==1,'Expected one slide')
        page=doc[0]
        require(abs(page.rect.width/page.rect.height-width/height)<.002,'PPT aspect ratio')
        pm=page.get_pixmap(matrix=fitz.Matrix(width/page.rect.width,height/page.rect.height))
        require(width<=pm.width<=width+1 and height<=pm.height<=height+1,'PPT canvas size')
        Image.frombytes('RGB',(pm.width,pm.height),pm.samples).crop((0,0,width,height)).save(ppt)
        info=dict(draw_trim=extra,ppt_fonts=sorted({font[3] for font in page.get_fonts()}),
                  ppt_images=len(page.get_images()),replacement_chars=page.get_text().count('\ufffd'))
    pdf.rename(folder/(stem.name+'-ppt.pdf'))
    return dict(draw=read_gray(draw),ppt=read_gray(ppt)),info


def check_sources(src,labels,ref):
    deck=Presentation(src.with_suffix('.pptx'))
    d=ET.parse(str(src.with_suffix('.drawio')),PARSER)
    require(len(deck.slides)==1 and len(d.findall('.//mxGraphModel'))==1,'Single page required')
    model=d.find('.//mxGraphModel')
    width,height=[float(model.get('page'+s)) for s in ('Width','Height')]
    scale=ref.shape[1]/width
    require(abs(scale*height-ref.shape[0])<.5 and
            abs(deck.slide_height/deck.slide_width*width-height)<.01,'Mismatched canvas')
    cells,shapes=native_labels(d,deck)
    require(len(labels)==len(cells)==len(shapes)>0,'Label count mismatch')
    for i,(a,c,h) in enumerate(zip(labels,cells,shapes)):
        require(not len(a) and not a.xpath('ancestor-or-self::*[@transform]') and
                a.text==c.get('value')==h.text and '\n' not in h.text and
                len(h.text_frame.paragraphs[0].runs)==1 and h.rotation==0 and
                c.get('style','').startswith('text;') and c.get('parent')=='1' and
                'rotation=' not in c.get('style') and c.find('mxGeometry') is not None,
                'Unsupported or mismatched label '+str(i))
        if len(tokens(a.text))>1:
            require(not d.xpath('//*[@source=$v or @target=$v or @parent=$v]',v=c.get('id')),
                    'Cannot split connected label '+str(i))
    return scale


def verify(stem,rows,plans):
    d=ET.parse(str(stem.with_suffix('.drawio')),PARSER)
    p=Presentation(stem.with_suffix('.pptx'))
    dc,pc=native_labels(d,p)
    counts={}
    for k,actual in [('draw',[c.get('value') for c in dc]),('ppt',[s.text for s in pc])]:
        expected=[]
        for i,r in enumerate(rows):
            words=[t['text'] for t in r['parts']] if plans[k][i] is not None else [r['text']]
            require(''.join(''.join(words).split())==''.join(r['text'].split()),'Lost token')
            expected.extend(words)
        require(expected==actual,'Text changed in '+k)
        counts[k]=len(actual)
    for entries in [list(d.iter('mxCell')),p.slides[0]._element.xpath('.//p:cNvPr')]:
        require(len(set(e.get('id') for e in entries))==len(entries),'Duplicate IDs')
    return counts


def tracking(ref,im,part,em):
    # 片段两端位移方向相反时，单纯平移无法消除误差。用两端三分之一区域估算每个字间的修正。
    t=part['text']
    if len(t)<4 or not re.fullmatch('[A-Za-z0-9:.-]+',t):
        return None
    x,y,u,v=part['box']
    w=(u-x)//3
    ends=[]
    for a in (x,u-w):
        hit=locate(im,ref[y:v,a:a+w],a+w/2,(y+v)/2,.23*em,.17*em)
        if hit is None or hit[2]<.77:
            return None
        ends.append((a-hit[0],y-hit[1]))
    (l,top),(r,bottom)=ends
    if abs(top-bottom)>1 or not 3<=abs(r-l)<=.19*em:
        return None
    inc=(r-l)/max(2,len(t)*2/3)
    if abs(inc)>.036*em:
        return None
    return [round((l+r)/2),round((top+bottom)/2),round(inc,3)]


def propose(rows, scale, ref, images, previous, first):
    candidate=copy.deepcopy(previous)
    for engine,im in images.items():
        for i,row in enumerate(rows):
            if row['kind']=='text' or not row['parts']:
                continue
            moves=[]
            for j,part in enumerate(row['parts']):
                before=previous[engine][i]
                dx,dy=before[j] if before else (0,0)
                if not (first and row['kind']=='mixed'):
                    u,v=shift(ref,im,part,row['size']*scale,row.get('alternate',False))
                    dx+=u
                    dy+=v
                adjust=None
                if not first and engine=='ppt' and row['kind']=='mixed':
                    adjust=tracking(ref,im,part,row['size']*scale)
                moves.append(adjust or [dx,dy])
            if all(max(map(abs,v))<=min(20,.32*row['size']*scale) for v in moves):
                candidate[engine][i]=moves
    return candidate


def choose(errors, plans, rows):
    best={}
    for k in ENGINES:
        best[k]=[]
        for i,row in enumerate(rows):
            # 平局沿用原生整行，避免没有可见收益的碎片。
            j=min(range(len(errors)), key=lambda n:errors[n][k][i])
            best[k].append(plans[j][k][i])
    return best


def run(svg,output,reference,measure_only=False,measurements=None):
    src=svg.resolve().with_suffix('')
    name=src.name
    ref=read_gray((reference or src.parent)/(name+'.png'))
    xml=ET.parse(str(svg),PARSER)
    labels=xml.findall('.//{*}text')
    scale=check_sources(src,labels,ref)
    require(xml.getroot().get('viewBox','').split()[:2]==['0','0'],'Use a zero-origin SVG')
    # 字体可见性随导出环境而变化。允许在字体匹配的环境先锁定测量，文件变化后拒绝复用。
    key=hashlib.sha256(b'v2-type'+svg.read_bytes()+ref.tobytes()+str(ref.shape).encode()).hexdigest()
    if measurements:
        saved=json.loads((measurements/(name+'.measure.json')).read_text(encoding='utf8'))
        require(saved['sha256']==key and saved['scale']==scale,'Reference changed, remeasure')
        rows=saved['rows']
        require([r['text'] for r in rows]==[a.text for a in labels],'Measurement mismatch')
    else:
        rows=measure(labels,ref,scale)
    (output/(name+'.measure.json')).write_text(json.dumps(
        dict(sha256=key,scale=scale,rows=rows),ensure_ascii=False,indent=2),encoding='utf8')
    focus=[r for r in rows if r['kind']!='text']
    flagged=[r['index'] for r in rows if r.get('review')]
    print(name,'labels',len(rows),'manual review',flagged,flush=True)
    if measure_only:
        return
    require(not any(r.get('review') for r in focus),
            'Weak match on a target. Check fonts, PNG and SVG or supply verified measurements.')

    plans=[{k:[None]*len(rows) for k in ENGINES}]
    errors=[]
    renders=[]
    rendered=[]
    reuse=[]
    for n in range(3):
        dest=output/('round'+str(n))/name
        dest.parent.mkdir(exist_ok=True)
        if n==0:
            for ext in ('.drawio','.pptx'):
                shutil.copyfile(src.with_suffix(ext),dest.with_suffix(ext))
        else:
            build(src,dest,rows,scale,plans[n])
            verify(dest,rows,plans[n])
        images,info=render(dest,scale,ref)
        rendered.append(dest)
        renders.append(info)
        errors.append({k:losses(ref,images[k],rows) for k in ENGINES})
        if n<2:
            next_plan=propose(rows,scale,ref,images,plans[n],n==0)
            if next_plan in plans:
                reuse.append(dict(stage='proposal',round=plans.index(next_plan)))
                break
            plans.append(next_plan)
    best=choose(errors,plans,rows)
    reverted=[]
    attempted=[]
    for attempt in range(3):
        require(best not in attempted,'Calibration rollback repeated a rejected candidate')
        attempted.append(copy.deepcopy(best))
        if best in plans:
            # 复用本次运行内完全相同方案的原生文件和配套导出件。仍重新读取
            # 两份实际图像并逐标签检查，不借用其他目录、旧运行或相似候选的分数。
            index=plans.index(best)
            dest,info=rendered[index],renders[index]
            counts=verify(dest,rows,best)
            images={k:read_gray(dest.parent/f'{name}-{k}.png') for k in ENGINES}
            reuse.append(dict(stage='verification',round=index))
        else:
            dest=output/('check'+str(attempt))/name
            build(src,dest,rows,scale,best)
            counts=verify(dest,rows,best)
            images,info=render(dest,scale,ref)
        final={k:losses(ref,images[k],rows) for k in ENGINES}
        bad=[(k,i) for k in ENGINES for i,v in enumerate(final[k]) if v>errors[0][k][i]+.01]
        if not bad:
            break
        reverted.extend(bad)
        for k,i in bad:
            if attempt or best[k][i] is None:
                best[k]=[None]*len(rows)
            else:
                best[k][i]=None
    require(not bad,'Unstable baseline, inspect checks before delivery')
    for ext in ('.drawio','.pptx','-draw.png','-ppt.png','-ppt.pdf'):
        shutil.copyfile(dest.parent/(name+ext),output/(name+ext))
    report=dict(size=ref.shape[::-1],scale=scale,counts=counts,rounds=renders,
                final=info,rollback=reverted,rows=rows,summary={},reused=reuse)
    for i,r in enumerate(rows):
        for k in ENGINES:
            r[k]=dict(before=errors[0][k][i],after=final[k][i],offsets=best[k][i],
                      trials=[a[k][i] for a in errors[1:]])
    for kind in ('mixed','formula','script','text'):
        group=[r for r in rows if r['kind']==kind and r['parts']]
        if not group:
            continue
        report['summary'][kind]={'n':len(group)}
        for k in ENGINES:
            mean=lambda key:float(np.mean([r[k][key] for r in group]))
            report['summary'][kind][k]=dict(before=mean('before'),after=mean('after'),
                better=sum(r[k]['after']<r[k]['before']-.01 for r in group))
    # 报告字体清单与疑似回退，不把 PDF 字体清单误作逐字形正确的证明。
    norm=lambda s: re.sub('[^a-z0-9]', '',s.lower())
    used=[norm(v.split('+')[-1]) for v in info['ppt_fonts']]
    report['missing_families']=sorted({r['face'] for r in rows if
        not any(norm(r['face'].split(',')[0]) in v for v in used)})
    report['review']=[r['index'] for r in rows if r.get('review')]
    # 整行得分可能掩盖单个括号或数字被相邻字符遮挡。逐段检查并单独列出异常。
    report['glyph_review']=[]
    for r in rows:
        if r['kind'] not in ('mixed','script'):
            continue
        for t in r['parts']:
            patch=crop(ref,t['box'])
            for k in ENGINES:
                other=crop(images[k],t['box'])
                score=float(cv2.matchTemplate(other,patch,cv2.TM_CCOEFF_NORMED)[0,0])
                t[k+'_correlation']=round(score,3) if np.isfinite(score) else None
                if not np.isfinite(score) or score<.50:
                    report['glyph_review'].append([k,r['index'],t['text']])
    print(name,report['summary'],flush=True)
    (output/(name+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output',type=Path)
    cli.add_argument('svg',type=Path,nargs='+')
    cli.add_argument('--reference',type=Path,help='Approved PNG directory, defaults to SVG directory')
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--measure-only',action='store_true',help='Save reference anchors without editing')
    mode.add_argument('--measurements',type=Path,help='Use trusted measurement directory for this SVG and PNG')
    args=cli.parse_args()
    require(len({s.stem.casefold() for s in args.svg})==len(args.svg),'Duplicate basenames')
    require(all(s.suffix=='.svg' and '.' not in s.stem for s in args.svg),'Expected simple .svg names')
    args.output.mkdir(parents=True,exist_ok=False)
    for svg in args.svg:
        run(svg,args.output.resolve(),args.reference,args.measure_only,args.measurements)
