"""Propose small word-level moves from measured native ink, pending full re-export."""
from hashlib import sha256

import numpy as np
from PIL import Image
import pymupdf as fitz

from pptx_checks import reference_frame, WIDTH, HEIGHT
from pptx_control import origins


def motion(a,b,g):
    """只在单字中央搜索左右偏移，避开相邻字和空白。代价曲线过平或极小值在边界时放弃。"""
    x,y,r,t = g['box']
    margin = min(8,int((t-y)*.09),int((r-x)/3),int(x),int(WIDTH-r))
    if margin<2 or y<0 or t>HEIGHT:
        return
    x,r = round(x+margin*.55),round(r-margin*.55)
    y,t = int(y),int(t)
    crop = b[y:t,x:r]
    if not crop.size or np.ptp(crop)<30:
        return
    costs = [np.abs(a[y:t,x+i:r+i]-crop).mean() for i in range(-margin,margin+1)]
    i = int(np.argmin(costs))
    if not 0<i<len(costs)-1:
        return
    d = costs[i-1]+costs[i+1]-2*costs[i]
    if d<.12:
        return
    return float(i-margin+.5*(costs[i-1]-costs[i+1])/d)


def fit(samples):
    """拟合整词的统一字距和平移，不给单个字指定坐标或改变字号。"""
    pairs = [(i,v) for i,v in enumerate(samples) if v is not None]
    if not pairs:
        return
    step = 0
    if len(pairs)>=2:
        step = float(np.median([(y-v)/(j-i) for j,y in pairs for i,v in pairs if j>i]))
    offset = float(np.median([v-step*i for i,v in pairs]))
    n = len(samples)
    edge = max(abs(offset),abs(offset+(n-1)*step))
    if .52<=edge<=8 and abs(step)<=3 and abs(step)*n<=12:
        return offset,step


def align(group,chars,a,b,unit,plan):
    cursor = 0
    edits = []
    for k,word in enumerate(group.shapes):
        length = len(word.text)
        terms = fit([motion(a,b,g) for g in chars[cursor:cursor+length]])
        cursor += length
        if not terms:
            continue
        offset,step = terms
        dx = round(offset*unit)
        delta = round(step*unit/127)
        width = word.width+delta*127*(length-1)
        if width<=0 or word.left+dx<0 or word.left+dx+width>WIDTH*unit:
            continue
        props = word.text_frame.paragraphs[0].runs[0]._r.rPr
        value = int(props.get('spc','0'))+delta
        if abs(value)>1000:
            continue
        props.set('spc',str(value))
        word.left += dx
        word.width = width
        edits.append(dict(member=k+1,deltaEmu=dx,tracking=value))
    if edits:
        group._element.recalculate_extents()
        plan['inkCorrections'] = edits
        plan['nativeSha256'] = sha256(group._element.xml.encode('utf8')).hexdigest()
    return bool(edits)


def adjust(ppt,deck,pages,manifest,plans):
    """候选按真实组合稿 PDF 的字形顺序生成，分数只看重导的 RGB 页面。"""
    changed = []
    with fitz.open(ppt.with_suffix('.pdf')) as doc:
        for n,(row,p,slide,src,plan) in enumerate(zip(pages,doc,deck.slides,manifest,plans,strict=True)):
            targets = {c['shape']:c for c in row['checks'] if c['kind']=='text'
                       and c.get('shape') in plan and not c['passed'] and c.get('evidence')=='matched'}
            if not targets:
                continue
            glyphs = origins(p,row['checks'])
            ref = reference_frame(src['reference'],src['aspect'])
            scale = WIDTH/p.rect.width
            pix = p.get_pixmap(matrix=fitz.Matrix(scale,scale))
            dest = Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))
            a,b = [np.asarray(im.convert('L'),dtype=np.float32) for im in (ref,dest)]
            for group in slide.shapes:
                k = group.shape_id
                if k in targets and targets[k]['id'] in glyphs:
                    chars = glyphs[targets[k]['id']]
                    if align(group,chars,a,b,deck.slide_width/WIDTH,plan[k]):
                        changed.append((n,k))
    return changed
