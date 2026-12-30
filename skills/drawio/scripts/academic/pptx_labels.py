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
            preceding_space = None
            for span in line['spans']:
                for ch in span['chars']:
                    if not visible(ch['c']):
                        # 旋转后的行要沿实际阅读方向量原空格的末端。
                        dy = line.get('dir',(1,0))[1]
                        end = ch['bbox'][1 if dy<0 else 3]*sy if dy in (-1,1) else ch['bbox'][2]*sx
                        preceding_space = end if ch['c']==' ' else None
                        continue
                    result.append(dict(c=ch['c'],font=span['font'],y=ch['origin'][1]*sy,
                                       x=ch['origin'][0]*sx,spaceEnd=preceding_space,
                                       direction=line.get('dir') if line.get('wmode')==0 else None,
                                       box=[round(v*(sy if i%2 else sx),2) for i,v in enumerate(ch['bbox'])]))
                    preceding_space = None
    return result


def mixed_spacing(text,glyphs,em,direction=0):
    """只测量中西文交界处额外产生的间隙，保留原有空格及其本身的宽度。"""
    gaps = []
    j = -1
    for i,ch in enumerate(text):
        if ch.isspace():
            continue
        j += 1
        if j==0 or i<2 or text[i-1]!=' ':
            continue
        prev = text[i-2]
        # 尺寸单位、括号和百分数也可能紧靠汉字。只处理一个明确的原空格，
        # 是否有可移除的额外间距仍由实测决定，不能猜测两个标点之间的字距。
        other = ch if CJK.match(prev) else prev if CJK.match(ch) else ''
        if not (other and other.isascii() and other.isprintable() and not other.isspace()):
            continue
        end = glyphs[j].get('spaceEnd')
        if end is not None:
            excess = direction*(glyphs[j]['y']-end) if direction else glyphs[j]['x']-end
            if 0.05*em < excess < .35*em:
                gaps.append(dict(after=i-2,excessPx=round(excess,4)))
    return gaps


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


def check_vertical(item,label,shape,got,parts,emu,direction):
    """旋转 ±90° 后沿 y 轴阅读，x 坐标才是基线。只识别横排文字的正交旋转。"""
    directions = sorted({tuple(g['direction']) for g in got if g['direction'] is not None})
    item.update(baselineAxis='x',sourceDirection=[0,direction],pdfDirections=[list(d) for d in directions],
                nativeAngle=shape.rotation if shape is not None else None)
    if shape is None or item.get('failure') or item.get('manualReview'):
        return
    if shape.rotation%360 != label['angle']%360:
        item['failure'] = 'Native axis label has wrong rotation'
        return
    if any(g['direction'] is None for g in got):
        item['manualReview'] = 'Cannot verify PDF axis text direction or writing mode'
        return
    if directions!=[(0,direction)]:
        item['failure'] = 'PDF axis text has wrong direction'
        return
    if any(direction*(b['y']-a['y'])<=0 for a,b in zip(got,got[1:])):
        item['manualReview'] = 'Axis glyph order or spacing is ambiguous'
        return
    ordinary = [p for p in parts if not p['shift']]
    if not ordinary or label['text'].strip()!=label['text']:
        item['manualReview'] = 'No reliable ordinary baseline or visible axis anchor'
        return
    # 字符外框中心必须仍在源框中。此外沿阅读方向独立核对首端、中心或末端，
    # 防止同样的字串在轴上平移后仍被错误地认领。
    low,high = item['pdfBox'][1::2]
    start,end = (low,high) if direction>0 else (high,low)
    anchor = {'start':start,'middle':(low+high)/2,'end':end}[label['align']]
    expected = label['anchor'][1]/emu
    em = max(p['em'] for p in ordinary)
    item.update(sourceAnchorY=round(expected,3),pdfAnchorY=round(anchor,3))
    # 文本框绕中心旋转，旋转前的宽度决定两端各距中心多远。同步核对原生框，
    # 避免拿一份正确但过期的 PDF 给已沿纵轴移动的 PPT 对象放行。
    offset = {'start':.5,'middle':0,'end':-.5}[label['align']]
    native = (shape.top+shape.height/2-direction*offset*shape.width)/emu
    if abs(native-expected)>max(1.5,.06*em):
        item['failure'] = 'Displaced native axis label along reading direction'
        return
    if abs(anchor-expected)>max(1.5,.06*em):
        item['failure'] = 'Displaced axis label along reading direction'
        return
    for p in parts:
        if p['shift']:
            continue
        if any(abs(g['x']-item['pdfBaseline'])>max(1.5,.06*p['em'])
               for g in got[p['start']:p['end']]):
            item['failure'] = 'Inconsistent axis text baselines'
            return
    # 只允许针对同一条已确认的基线作小幅水平修正，不能消除本轮失败。
    delta = item['baselineCorrection']
    if abs(delta)<=.32*em:
        item['axisCorrectionX'] = delta
    if abs(delta)>max(1.5,.06*em):
        item['failure'] = 'Axis baseline displaced from source'


def named_cjk_changes(label,glyphs):
    """已知中文字体之间也可能回退。按字符核对显式东亚字体，匿名子集另走字形验证。"""
    def face(name):
        base = re.sub(r'[-_\s]','',name.split('+')[-1]).casefold()
        # 同一个字体的 Office 本地名称可能与 PDF PostScript 名不同。
        aliases = {'苹方简':'pingfangsc','宋体简':'songtisc','黑体简':'heitisc',
                   '微软雅黑':'microsoftyahei','宋体':'simsun','黑体':'simhei'}
        return aliases.get(base,base)
    wanted = [run.get('cjkFamily') for run in label['runs'] for _ in visible(run['text'])]
    changes = []
    for i,(family,g) in enumerate(zip(wanted,glyphs,strict=True),1):
        actual = g['font']
        if (family and CJK.search(g['c']) and CJK_FONTS.search(actual)
                and not face(actual).startswith(face(family))):
            changes.append(dict(index=i,character=g['c'],expected=family,actual=actual))
    return changes


def text_sites(labels,slide,page,emu,canvas,*,verify_cjk=None,verify_named=None):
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
        angle = label['angle']%360
        direction = {90:1,270:-1}.get(angle)
        if ambiguous or (angle and not direction):
            item['manualReview'] = 'Overlapping instances or rotated label. Check positioning manually.'
        # 登记名差异只允许对经实际嵌入字形核实的那个字符消歧。另一个字、
        # 同名但不同字形、无法读取字库都不能借用此结果。
        verified = set()
        if verify_named:
            registered = verify_named(label,got)
            verified.update(registered['indices'])
            if verified or registered['unverified']:
                item['registeredFontProof'] = registered
            if registered['unverified']:
                item['manualReview'] = 'Unverified registered CJK face, weight or glyph.'
        if any(i not in verified and CJK.search(ch['c']) and not CJK_FONTS.search(ch['font'])
               for i,ch in enumerate(got,1)):
            proof = verify_cjk(label,got) if verify_cjk else None
            if proof:
                item['fontProof'] = proof
            else:
                item['manualReview'] = 'Unrecognized CJK font. Verify the actual glyphs.'
        changes = [c for c in named_cjk_changes(label,got) if c['index'] not in verified]
        if changes:
            item['namedFontChanges'] = changes
            item['manualReview'] = 'CJK family differs from the explicitly requested face.'
        item['pdfBox'] = bounds([g['box'] for g in got])
        item['pdfFonts'] = sorted({g['font'] for g in got})
        item['_glyphBoxes'] = [g['box'] for g in got]
        if direction and len(label['runs'])==1 and CJK.search(text):
            item['axisSpacing'] = mixed_spacing(label['text'],got,parts[0]['em'],direction)
        if not angle and len(label['runs'])==1 and CJK.search(text):
            item['mixedSpacing'] = mixed_spacing(label['text'],got,parts[0]['em'])
        # 字符提取顺序吻合仍可能出现在错误位置。逐字符中心必须落入源标签框，
        # 这样重复文字移到另一栏也不能仅凭字符串相同蒙混通过。
        if not angle or direction:
            for g in got:
                a,b,c,d = g['box']
                if not (box[0]<=(a+c)/2<=box[2] and box[1]<=(b+d)/2<=box[3]):
                    if item.get('mixedSpacing') and not item.get('failure'):
                        # 原生文字与 PDF 字符一一对应时，允许对有实测附加字距的
                        # 溢出对象试排。该轮仍明确失败，只有复验完全回框才能通过。
                        item['spacingOverflow'] = True
                    item['failure'] = 'PDF character outside fixed source label'
                    break
        axis = 'x' if direction else 'y'
        ordinary = [g[axis] for p in parts if not p['shift'] for g in got[p['start']:p['end']]]
        origin = label['anchor'][0 if direction else 1]/emu
        baseline = median(ordinary) if ordinary else origin
        item['sourceBaseline'] = round(origin,3)
        if ordinary:
            item['pdfBaseline'] = round(baseline,3)
            item['baselineCorrection'] = round(origin-baseline,3)
        if direction:
            check_vertical(item,label,shape,got,parts,emu,direction)
        for part in parts:
            shift = part['shift']
            if not shift:
                continue
            glyphs = got[part['start']:part['end']]
            # 上标始终为正。顺时针转 90° 后上方朝右，逆时针则朝左。
            delta = [(direction*(g['x']-baseline) if direction else baseline-g['y']) for g in glyphs]
            script = dict(base,kind='superscript' if shift>0 else 'subscript',box=part['box'],
                          sourceText=text[part['start']:part['end']],sourceShift=round(shift,3),
                          runIndex=part['run'],
                          pdfShift=[round(min(delta),3),round(max(delta),3)],
                          pdfBox=bounds([g['box'] for g in glyphs]))
            native = shape.text_frame.paragraphs[0].runs if shape is not None else []
            props = native[part['run']]._r.rPr if part['run']<len(native) else None
            if props is None or shift*int(props.get('baseline','0'))<=0:
                script['failure'] = 'Missing or inverted native script baseline'
            elif direction:
                size = native[part['run']].font.size
                if not size or abs(size/emu*int(props.get('baseline'))/100000-shift)>max(1.5,.06*part['em']):
                    script['failure'] = 'Wrong native axis script offset'
            if (angle and not direction) or abs(shift)<1:
                script['manualReview'] = 'Insufficient baseline separation or rotated script'
            elif any(v*shift<=0 or abs(v-shift)>max(1.5,.06*part['em']) for v in delta):
                script['failure'] = 'Wrong script baseline or direction'
            elif direction and any(not part['box'][1]<=(g['box'][1]+g['box'][3])/2<=part['box'][3]
                                   for g in glyphs):
                script['failure'] = 'Axis script displaced along reading direction'
            sites.append(script)
    if shapes or len(used)!=len(chars):
        # 连续提取失败时可能是文字重排。不得把未匹配字符分摊给其他标签。
        sites[0]['unmatchedPdfCharacters'] = len(chars)-len(used)
        sites[0]['unmatchedNativeShapes'] = sorted(shapes)
        sites[0]['manualReview'] = 'Unassigned native text or PDF characters. Check reading order and duplicates.'
    return sites
