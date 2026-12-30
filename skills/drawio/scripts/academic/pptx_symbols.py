"""Opt-in proof and native trials for isolated symbols in CJK labels.

Source proof uses only a bounded synthetic text element. No user SVG, links,
font names from a document or PDF are passed as shell expressions.
"""
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import math
import re
import shutil
import subprocess
from time import monotonic
import unicodedata
from xml.etree import ElementTree as ET

from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn
import pymupdf as fitz

from pptx_checks import WIDTH, HEIGHT, slide_bounds, reference_frame, save_crops
from pptx_labels import CJK, visible, text_sites


def _signature(font, name):
    """只核对原生 TrueType 字形，不把轮廓写回图稿。子集字形编号不能用作证据。"""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    if 'glyf' not in font or 'fvar' in font or name=='.notdef':
        return None
    glyphs = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    if pen.value:
        key = (font['head'].unitsPerEm,font['hmtx'][name][0],pen.value)
        return sha256(repr(key).encode()).hexdigest()


@lru_cache(maxsize=128)
def _face(pattern, char, postscript):
    from fontTools.ttLib import TTFont
    fc = shutil.which('fc-match')
    if not fc or not re.fullmatch(r'[\w .\-]{1,96}',pattern):
        return
    arg = ':postscriptname='+pattern if postscript else pattern.replace('-',r'\-')
    path,index = subprocess.check_output(
        [fc,'--format','%{file}\n%{index}\n','--',arg],text=True,encoding='utf8',timeout=2,
        stderr=subprocess.DEVNULL).splitlines()
    with TTFont(path,fontNumber=int(index),lazy=True) as font:
        family = font['name'].getBestFamilyName()
        ps = font['name'].getDebugName(6)
        if not (family and ps and (ps if postscript else family)==pattern):
            return
        glyph = (font.getBestCmap() or {}).get(ord(char))
        if not glyph or font['head'].macStyle&3:
            return
        return (family,ps,font['hmtx'][glyph][0]/font['head'].unitsPerEm,
                _signature(font,glyph) if postscript else None)


def _signature_pdf(page, ps, gid):
    """原图探针、本机字体和 LO 实际导出的同一字符都要相符。"""
    from fontTools.ttLib import TTFont
    entries = {key for key,kind,_,name,*_ in page.get_fonts()
               if kind=='ttf' and name.split('+')[-1]==ps}
    if len(entries)!=1 or gid<=0:
        return
    data = page.parent.extract_font(entries.pop())[-1]
    if not data or len(data)>8000000:
        return
    with TTFont(BytesIO(data),lazy=True) as font:
        return _signature(font,font.getGlyphOrder()[gid])


def _reproduce(label, shape, aspect, reference, unit):
    """仅绘制这个标签的无外链、无 CSS 探针，按原图的真实像素核对墨迹及周边。"""
    tool = shutil.which('rsvg-convert')
    if not tool:
        return
    run = label['runs'][0]
    family = run['family']
    if not re.fullmatch(r'[\w .\-]{1,96}',family):
        return
    ox,oy,pw,ph = slide_bounds(aspect)
    width = .965*min(WIDTH,HEIGHT*aspect)*run['sourceSize']*unit/run['size']
    height = width/aspect
    if any(abs(t-round(t))>.01 or not 1<=t<=32768 for t in (width,height)):
        return
    width,height = round(width),round(height)
    x = round((label['anchor'][0]/unit-ox)*width/pw,4)
    y = round((label['anchor'][1]/unit-oy)*height/ph,4)
    with Image.open(reference) as ref:
        if ref.width*ref.height>8000000 or max(ref.size)>16384:
            return
        root = ET.Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(ref.width),
                          height=str(ref.height),viewBox=f'0 0 {width} {height}')
        text = ET.SubElement(root,'text',{'font-family':family,'font-size':str(run['sourceSize']),
                             'text-anchor':label['align'],'x':str(x),'y':str(y),
                             'fill':'#'+str(shape.text_frame.paragraphs[0].runs[0].font.color.rgb)})
        if label['angle']:
            text.set('transform',f"rotate({label['angle']} {x} {y})")
        text.text = label['text']
        def render(fmt):
            return subprocess.check_output([tool,'-f',fmt],input=ET.tostring(root,encoding='utf-8'),
                                           stderr=subprocess.DEVNULL,timeout=3)
        sample = Image.open(BytesIO(render('png'))).convert('RGBA')
        bounds = sample.getbbox()
        if not bounds or sample.size!=ref.size:
            return
        def opaque(im):
            crop = im.crop(bounds).convert('RGBA')
            return Image.alpha_composite(Image.new('RGBA',crop.size,'white'),crop).tobytes()
        if opaque(sample)!=opaque(ref):
            return
    return render('pdf')


def _faces(run):
    return [run._r.rPr.find(qn('a:'+slot)).get('typeface') for slot in ('latin','ea','cs')]


def _eligible(label,shape):
    """仅处理一段正文中的孤立非 ASCII 符号。邻字作为锚点，富文本、公式或歧义全部跳过。"""
    if (not label or len(label['runs'])!=1 or label['text']!=shape.text or
            shape.rotation not in (0,90,270) or shape.rotation!=label['angle']%360):
        return
    run = label['runs'][0]
    text = label['text']
    if (not 3<=len(text)<=80 or not CJK.search(text) or
            run.get('bold') or run.get('italic') or run.get('shift')):
        return
    def symbol(ch):
        return not ch.isascii() and unicodedata.category(ch)[0] in ('S','P')
    indexes = [i for i,ch in enumerate(text) if symbol(ch)]
    if len(indexes)!=1:
        return
    idx, = indexes
    if not 0<idx<len(text)-1 or text[idx-1].isspace() or text[idx+1].isspace():
        return
    runs = shape.text_frame.paragraphs[0].runs
    if (len(shape.text_frame.paragraphs)!=1 or not runs or
            len({r.font.size for r in runs})!=1 or
            any(r._r.rPr is None or any(r._r.rPr.find(qn('a:'+slot)) is None
                for slot in ('latin','ea','cs')) for r in runs) or
            any(int(r._r.rPr.get('baseline','0')) for r in runs) or
            any(_faces(r)!=_faces(runs[0]) for r in runs)):
        return
    return idx


def _detect(label,shape,aspect,reference,unit):
    idx = _eligible(label,shape)
    if idx is None or not shutil.which('rsvg-convert') or not shutil.which('fc-match'):
        return
    run,text = label['runs'][0],label['text']
    left = _face(run['family'],text[idx-1],False)
    if not left:
        return
    data = _reproduce(label,shape,aspect,reference,unit)
    if not data:
        return
    with fitz.open(stream=data,filetype='pdf') as doc:
        page = doc[0]
        trace = [(tbl['font'],chr(code),gid,point,tbl['dir']) for tbl in page.get_texttrace()
                 for code,gid,point,_ in tbl['chars'] if not chr(code).isspace()]
        if ''.join(u[1] for u in trace)!=visible(text):
            return
        n = len(visible(text[:idx]))
        ps,char,gid,point,vec = trace[n]
        if ps==left[1] or ps.startswith(('CairoFont','Type3','Unnamed')):
            return
        face = _face(ps,char,True)
        if (not face or not face[3] or face[0]==run['family'] or
                face[3]!=_signature_pdf(page,ps,gid)):
            return
        # 用 PDF 中相邻字的起点差，估计转入、转出该符号时的字距。
        ox,oy,w,h = slide_bounds(aspect)
        axis = 0 if shape.rotation==0 else 1
        if tuple(vec)!={0:(1,0),90:(0,1),270:(0,-1)}[shape.rotation]:
            return
        factor = (w/page.rect.width if axis==0 else h/page.rect.height)*vec[axis]
        incoming = factor*(point[axis]-trace[n-1][3][axis])
        outgoing = factor*(trace[n+1][3][axis]-point[axis])
        origin = [round(ox+point[0]*w/page.rect.width,4),round(oy+point[1]*h/page.rect.height,4)]
        return dict(index=idx,visibleIndex=n,char=char,family=face[0],postscript=ps,
                    glyph=face[3],previousWidth=left[2],width=face[2],
                    origin=origin,direction=list(vec),em=round(run['size']/unit,5),
                    sourceFaces=_faces(shape.text_frame.paragraphs[0].runs[0]),
                    incoming=round(incoming,5),outgoing=round(outgoing,5))


def _trials(label,shape,aspect,reference,unit):
    """失败时不更换字族。最多 16 档，和原有试排共用总预算。"""
    try:
        proof = _detect(label,shape,aspect,reference,unit)
        if not proof:
            return
        em = label['runs'][0]['size']/unit
        current = shape.text_frame.paragraphs[0].runs[0].font.size/unit
        sign = {0:0,90:1,270:-1}[shape.rotation]
        for size in dict.fromkeys((em,current)):
            if not .98<=size/current<=1.02:
                continue
            for bias in (.16,-.16):
                before = proof['incoming']-proof['previousWidth']*size+bias
                after = proof['outgoing']-proof['width']*size
                if max(abs(before),abs(after))>min(2,.05*em):
                    continue
                for offset in (0,.25,-.25,.125):
                    x,y = (0,offset*sign) if sign else (offset,0)
                    yield dict(dx=x,dy=y,sizePercent=round(100*(size/current-1),5),
                               naturalSymbol=dict(proof,before=round(before*unit/127),
                                                  after=round(after*unit/127),
                                                  sizeDelta=round((size-em)*unit/127)))
    except Exception:
        # 工具不存在、字型不支持、映射不可信或字形损坏时走原路径。
        return


class Budget:
    """先过滤非候选，限制额外外部探测次数和耗时。原有页数、对象总量、字号限制仍单独生效。"""
    def __init__(self):
        self.count = 0
        self.elapsed = 0

    def trials(self,label,shape,aspect,reference,unit):
        if self.count>=8 or self.elapsed>=10 or _eligible(label,shape) is None:
            return []
        self.count += 1
        start = monotonic()
        try:
            return list(_trials(label,shape,aspect,reference,unit))
        finally:
            self.elapsed += monotonic()-start


def split_symbol(para,plan):
    """在原有段内保留字符、字号、颜色及字重，只调整符号字族和换字体处的字距。"""
    pos = 0
    idx = plan['index']
    for run in para.runs:
        token = run.text
        node = run._r
        native = int(node.rPr.get('spc','0'))
        delta = plan['sizeDelta']*(1 if CJK.search(token) else .65)
        native -= round(delta*(2 if token.endswith(' ') else 1))
        cuts = sorted({0,len(token)}|{j-pos for j in (idx-1,idx,idx+1) if pos<j<pos+len(token)})
        for start,end in zip(cuts,cuts[1:]):
            piece = deepcopy(node)
            piece.find(qn('a:t')).text = token[start:end]
            props = piece.find(qn('a:rPr'))
            if start+pos==idx:
                if token[start:end]!=plan['char']:
                    raise ValueError('Changed native symbol')
                for tag in ('latin','ea','cs'):
                    props.find(qn('a:'+tag)).set('typeface',plan['family'])
                value = plan['after']
            else:
                value = plan['before'] if start+pos==idx-1 else native
            props.set('spc',str(value))
            node.addprevious(piece)
        node.getparent().remove(node)
        pos += len(token)


def inspect_symbol(page,site,plan,*,final=False):
    """按原文序号定位符号，再与独立源图、系统字形及已验证的试排位置交叉核对。"""
    item = dict(passed=False,character=plan['char'],sourceIndex=plan['index'],
                expectedFace=plan['postscript'],expectedGlyph=plan['glyph'],sourceOrigin=plan['origin'])
    try:
        if (site.get('manualReview') or site.get('failure') or
                site['sourceText'][plan['index']]!=plan['char']):
            return dict(item,reason='label-not-verified')
        left,top,right,bottom = site['_glyphBoxes'][plan['visibleIndex']]
        sx,sy = WIDTH/page.rect.width,HEIGHT/page.rect.height
        # 先查所有同位字符，再比对字体。提前按字体过滤会漏掉底下另一个同位字符。
        hits = [(span,gid,[round(x*sx,4),round(y*sy,4)]) for span in page.get_texttrace()
                for code,gid,(x,y),_ in span['chars'] if chr(code)==plan['char']
                and left-.5<=x*sx<=right+.5 and top-.5<=y*sy<=bottom+.5]
        if len(hits)!=1:
            return dict(item,reason='unlocated-or-ambiguous',matches=len(hits))
        span,gid,origin = hits[0]
        item.update(face=span['font'],origin=origin,direction=list(span['dir']))
        if (span['type']!=0 or span['opacity']!=1 or span['wmode']!=0 or
                list(span['dir'])!=plan['direction'] or span['font']!=plan['postscript']):
            return dict(item,reason='face-visibility-or-direction')
        if not math.dist(origin,plan['origin'])<=max(1.5,.06*plan['em']):
            return dict(item,reason='source-origin-mismatch')
        if final:
            # 同一候选必须按同一原生位置落字。只容许 PDF 写入的微小量化，
            # 禁止以整行框仍然通过、字序未变等理由接受二次导出的偏移。
            item.update(probeOrigin=plan.get('probeOrigin'))
            if not item['probeOrigin'] or not math.dist(origin,item['probeOrigin'])<=.1:
                return dict(item,reason='probe-origin-mismatch')
        item['glyph'] = _signature_pdf(page,span['font'],gid)
        if not item['glyph'] or item['glyph']!=plan['glyph']:
            return dict(item,reason='embedded-glyph-mismatch')
        return dict(item,passed=True)
    except Exception as exc:
        return dict(item,reason='glyph-proof-unavailable',detail=type(exc).__name__)


def _native(shape,label,plan):
    """拆段不能顺手改掉邻字，字号也不能突破原生试排的累计上限。"""
    if (shape.text!=label['text'] or shape.rotation!=label['angle']%360 or
            len(shape.text_frame.paragraphs)!=1 or len(label['runs'])!=1):
        return False
    source = max(12700,label['runs'][0]['size'])
    pos,found = 0,False
    for run in shape.text_frame.paragraphs[0].runs:
        if (not run.font.size or abs(run.font.size-source)>.02*source+127 or
                int(run._r.rPr.get('baseline','0')) or run.font.bold or run.font.italic):
            return False
        if pos==plan['index'] and run.text==plan['char']:
            found = True
            if _faces(run)!=[plan['family']]*3:
                return False
        elif _faces(run)!=plan['sourceFaces']:
            return False
        pos += len(run.text)
    return found


def _failure_crops(page,entry,result,output):
    """即使整行像素已过线，字形或落点证据不一致仍保存同框对照。"""
    if not output or 'box' not in result:
        return
    try:
        ref = reference_frame(entry['reference'],entry['aspect'])
        scale = WIDTH/page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale))
        image = Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))
        row = dict(id='symbol-'+str(result['shape']),box=result['box'],passed=False)
        save_crops(ref,image,[row],output,result['slide'])
        result.update(referenceCrop=row['referenceCrop'],renderedCrop=row['renderedCrop'])
    except Exception as exc:
        result['cropFailure'] = type(exc).__name__


def verify_deck(ppt,pdf,manifest,plans,pages,*,crops=None):
    """从实际整份 PPT 和 PDF 重读。保留逐字证据，不修改源框、评分、通过阈值。"""
    deck = Presentation(ppt)
    unit = deck.slide_width/WIDTH
    evidence = []
    with fitz.open(pdf) as doc:
        for number in sorted({c['slide'] for c in plans}):
            i = number-1
            cache = None
            for choice in (c for c in plans if c['slide']==number):
                sid,plan = choice['shape'],choice['edit']['naturalSymbol']
                result = dict(slide=number,shape=sid,character=plan['char'],passed=False)
                evidence.append(result)
                try:
                    if not 0<=i<min(len(doc),len(deck.slides),len(manifest),len(pages)):
                        raise ValueError('Missing slide')
                    if cache is None:
                        page,slide = doc[i],deck.slides[i]
                        labels = manifest[i]['labels']
                        cache = {r['shape']:r for r in text_sites(labels,slide,page,unit,(WIDTH,HEIGHT))
                                 if r['kind']=='text'}
                    label = next(t for t in labels if t['shape']==sid)
                    row = next(t for t in pages[i]['checks'] if t.get('shape')==sid and t['kind']=='text')
                    result.update(object=label['object'],label=label['id'],box=row['box'],region=row['id'])
                    shape = next(s for s in slide.shapes if s.shape_id==sid)
                    result.update(inspect_symbol(page,cache[sid],plan,final=True))
                    result['nativeRuns'] = _native(shape,label,plan)
                    if row.get('evidence')!='matched' or not result['nativeRuns']:
                        result.update(passed=False,reason=result.get('reason','unverified-text-or-native-runs'))
                except Exception as exc:
                    result.update(passed=False,reason='missing-or-invalid-evidence',detail=type(exc).__name__)
                if not result['passed'] and cache is not None:
                    _failure_crops(page,manifest[i],result,crops)
    return evidence
