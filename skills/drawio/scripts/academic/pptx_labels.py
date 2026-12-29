"""Compare fixed source labels with editable objects and positioned PDF characters."""
import math
import re
from collections import defaultdict
from functools import lru_cache
from statistics import median

import pymupdf as fitz


CJK = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]')
CJK_FONTS = re.compile(
    r'Songti|PingFang|Heiti|SimSun|SimHei|YaHei|Noto(?:Sans|Serif)CJK|SourceHan|'
    r'DengXian|WenQuanYi|STSong|STHeiti|宋体|宋體|黑体|黑體|苹方|蘋方|思源|微软雅黑|等线|文泉驿',re.I)


def visible(text):
    # 不做 NFKC，避免把 ¹、₁ 等有语义的字符折叠成普通数字。
    return ''.join(text.split())


@lru_cache(maxsize=12)
def metric(face):
    return fitz.Font(face)


def width(run,em):
    # 只用源信息在首次渲染前固定检测区域。内置字宽用于估算排版范围，
    # 不安装或替换字体。最终像素仍和独立原图直接比较。
    family = run['family'].lower()
    style = int(run['bold'])+2*int(run['italic'])
    if 'times' in family or family=='serif':
        faces = ('tiro','tibo','tiit','tibi')
    elif 'mono' in family or 'courier' in family:
        faces = ('cour','cobo','coit','cobi')
    else:
        faces = ('helv','hebo','heit','hebi')
    font = metric(faces[style])
    return em*sum(1 if CJK.match(c) else font.glyph_advance(ord(c)) for c in run['text'])


def bounds(boxes):
    return [min(b[0] for b in boxes),min(b[1] for b in boxes),
            max(b[2] for b in boxes),max(b[3] for b in boxes)]


def source_regions(label,emu,canvas):
    """按字体度量与原始基线建立整行框和上下标框。返回每段对应的非空白字符区间。"""
    x,y = [v/emu for v in label['anchor']]
    runs = label['runs']
    lengths = [width(run,run['size']/emu) for run in runs]
    cursor = -sum(lengths)*{'start':0,'middle':.5,'end':1}[label['align']]
    angle = math.radians(label['angle'])
    c,s = math.cos(angle),math.sin(angle)
    index = 0
    parts = []
    for run_index,(run,length) in enumerate(zip(runs,lengths)):
        text = visible(run['text'])
        em = run['size']/emu
        shift = run['shift']/emu
        if text:
            xy = [(x+c*u-s*v,y+s*u+c*v)
                  for u in (cursor-.06*em,cursor+length+.06*em)
                  for v in (-shift-.98*em,-shift+.3*em)]
            xx,yy = zip(*xy)
            box = [max(0,math.floor(min(xx))),max(0,math.floor(min(yy))),
                   min(canvas[0],math.ceil(max(xx))),min(canvas[1],math.ceil(max(yy)))]
            if box[0]>=box[2] or box[1]>=box[3]:
                raise ValueError(f'Label outside slide: {label["object"]}')
            parts.append(dict(box=box,shift=shift,start=index,end=index+len(text),em=em,run=run_index))
            index += len(text)
        cursor += length
    return parts


def pdf_chars(page,canvas):
    """保留每个 PDF 字符的坐标和基线，按页独立匹配，避免同名标签重复记分。"""
    sx,sy = canvas[0]/page.rect.width,canvas[1]/page.rect.height
    result = []
    raw = page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)
    for block in raw['blocks']:
        for line in block.get('lines',()):
            for span in line['spans']:
                for ch in span['chars']:
                    if not visible(ch['c']):
                        continue
                    result.append(dict(c=ch['c'],font=span['font'],y=ch['origin'][1]*sy,
                                       box=[round(v*(sy if i%2 else sx),2) for i,v in enumerate(ch['bbox'])]))
    return result


def match(text,box,chars,stream,starts,used):
    """同名标签按最接近源中心的一组连续字符配对，禁止复用同一 PDF 字符。"""
    candidates = []
    for i in starts.get(text[0],()):
        if i in used or not stream.startswith(text,i):
            continue
        group = range(i,i+len(text))
        if any(j in used for j in group):
            continue
        found = bounds([chars[j]['box'] for j in group])
        distance = math.hypot(found[0]+found[2]-box[0]-box[2],found[1]+found[3]-box[1]-box[3])/2
        candidates.append((distance,i))
    if not candidates:
        return [],False
    candidates.sort()
    ambiguous = len(candidates)>1 and abs(candidates[0][0]-candidates[1][0])<1
    i = candidates[0][1]
    used.update(range(i,i+len(text)))
    return chars[i:i+len(text)],ambiguous


def text_sites(labels,slide,page,emu,canvas):
    shapes = {q.shape_id:q for q in slide.shapes if getattr(q,'text','').strip()}
    if not labels:
        if shapes:
            raise ValueError('Missing source text manifest. Use pptx_loop.py to check labels.')
        return []
    chars = pdf_chars(page,canvas)
    stream = ''.join(ch['c'] for ch in chars)
    starts = defaultdict(list)
    for i,ch in enumerate(chars):
        starts[ch['c']].append(i)
    used = set()
    sites = []
    for label in labels:
        parts = source_regions(label,emu,canvas)
        box = bounds([part['box'] for part in parts])
        text = visible(label['text'])
        got,ambiguous = match(text,box,chars,stream,starts,used)
        shape = shapes.pop(label['shape'],None)
        base = dict(label=label['id'],object=label['object'],shape=label['shape'])
        item = dict(base,kind='text',box=box,sourceText=label['text'],matchedCharacters=len(got))
        sites.append(item)
        if shape is None or shape.text != label['text']:
            item['failure'] = 'Native editable text differs from source'
        if not got:
            if not chars or '\ufffd' in stream or '(cid:' in stream:
                item['manualReview'] = 'PDF text extraction unavailable or undecodable'
            else:
                item['failure'] = 'Missing, changed or reordered PDF characters'
            for part in parts:
                if part['shift']:
                    sites.append(dict(base,kind='superscript' if part['shift']>0 else 'subscript',
                                      box=part['box'],sourceText=text[part['start']:part['end']],
                                      manualReview='Cannot establish script baseline without matching text'))
            continue
        if ambiguous or label['angle']%360:
            item['manualReview'] = 'Overlapping instances or rotated label. Check positioning manually.'
        if any(CJK.search(ch['c']) and not CJK_FONTS.search(ch['font']) for ch in got):
            item['manualReview'] = 'Unrecognized CJK font. Verify the actual glyphs.'
        item['pdfBox'] = bounds([g['box'] for g in got])
        item['pdfFonts'] = sorted({g['font'] for g in got})
        item['_glyphBoxes'] = [g['box'] for g in got]
        # 字符提取顺序吻合仍可能出现在错误位置。逐字符中心必须落入源标签框，
        # 这样重复文字移到另一栏也不能仅凭字符串相同蒙混通过。
        if not label['angle']%360:
            for g in got:
                a,b,c,d = g['box']
                if not (box[0]<=(a+c)/2<=box[2] and box[1]<=(b+d)/2<=box[3]):
                    item['failure'] = 'PDF character outside fixed source label'
                    break
        ordinary = [g['y'] for p in parts if not p['shift'] for g in got[p['start']:p['end']]]
        origin = label['anchor'][1]/emu
        baseline = median(ordinary) if ordinary else origin
        item['sourceBaseline'] = round(origin,3)
        if ordinary:
            item['pdfBaseline'] = round(baseline,3)
            item['baselineCorrection'] = round(origin-baseline,3)
        for part in parts:
            shift = part['shift']
            if not shift:
                continue
            glyphs = got[part['start']:part['end']]
            delta = [baseline-g['y'] for g in glyphs]
            script = dict(base,kind='superscript' if shift>0 else 'subscript',box=part['box'],
                          sourceText=text[part['start']:part['end']],sourceShift=round(shift,3),
                          runIndex=part['run'],
                          pdfShift=[round(min(delta),3),round(max(delta),3)],
                          pdfBox=bounds([g['box'] for g in glyphs]))
            native = shape.text_frame.paragraphs[0].runs if shape is not None else []
            props = native[part['run']]._r.rPr if part['run']<len(native) else None
            if props is None or shift*int(props.get('baseline','0'))<=0:
                script['failure'] = 'Missing or inverted native script baseline'
            if label['angle']%360 or abs(shift)<1:
                script['manualReview'] = 'Insufficient baseline separation or rotated script'
            elif any(v*shift<=0 or abs(v-shift)>max(1.5,.06*part['em']) for v in delta):
                script['failure'] = 'Wrong script baseline or direction'
            sites.append(script)
    if shapes or len(used)!=len(chars):
        # 连续提取失败时可能是文字重排。不得把未匹配字符分摊给其他标签。
        sites[0]['unmatchedPdfCharacters'] = len(chars)-len(used)
        sites[0]['unmatchedNativeShapes'] = sorted(shapes)
        sites[0]['manualReview'] = 'Unassigned native text or PDF characters. Check reading order and duplicates.'
    return sites
