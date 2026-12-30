"""Explain overlapping failed wire checks. No change to the QA score, mask or verdict."""
import io
import math
import subprocess

from lxml import etree as ET
import numpy as np
from PIL import Image

from pptx_checks import HEIGHT, WIDTH, reference_frame
from pptx_mx import xml
from pptx_refine import overlap


def _layers(svg,png,ratio,binary):
    """只拆分 original_svg 已验证的简单自包含图形。原稿和两层合成都须逐像素吻合。"""
    art = {'path','rect','line','circle','ellipse','polygon','polyline'}
    root = xml(svg)
    for node in root.iter():
        if not isinstance(node.tag,str):
            continue
        tag = ET.QName(node)
        if (tag.namespace not in (None,'http://www.w3.org/2000/svg')
                or tag.localname not in art|{'svg','g','text','tspan','title','desc'}):
            raise ValueError('Unsupported SVG layer structure')
    with Image.open(png) as im:
        w,h = im.size
        if w*h>16000000 or max(w,h)>32768:
            raise ValueError('Reference too large for extra layer renders')
        expected = im.convert('RGBA')

    def paint(content):
        data = subprocess.check_output([binary,'-w',str(w),'-h',str(h)],input=content,timeout=90)
        with Image.open(io.BytesIO(data)) as im:
            if im.size!=(w,h):
                raise ValueError('Layer render size differs from reference')
            return im.convert('RGBA'),data

    if paint(svg)[0].tobytes()!=expected.tobytes():
        raise ValueError('Original SVG render differs from the reference PNG')
    layers,frames = [],[]
    for removed in (art,{'text'}):
        layer = xml(svg)
        for node in list(layer.iterdescendants()):
            if isinstance(node.tag,str) and ET.QName(node).localname in removed:
                node.getparent().remove(node)
        image,data = paint(ET.tostring(layer,encoding='utf8'))
        layers.append(image)
        frames.append(reference_frame(io.BytesIO(data),ratio))
    if Image.alpha_composite(layers[1],layers[0]).tobytes()!=expected.tobytes():
        raise ValueError('Recombined SVG layers differ from the reference PNG')
    return frames


def pdf_ink(page):
    """保留绘制边界。仅跳过最初的纯白填充背景，其他图形碰到字迹就拒绝归因。"""
    try:
        white = {d['seqno'] for d in page.get_drawings() if d['type']=='f' and d['fill']==(1.,1.,1.)}
        scale = (WIDTH/page.rect.width,HEIGHT/page.rect.height)*2
        commands = []
        for i,(kind,bounds) in enumerate(page.get_bboxlog()):
            if not commands and kind=='fill-path' and i in white:
                continue
            commands.append((kind,[v*s for v,s in zip(bounds,scale)]))
        return commands
    except (AttributeError,KeyError,RuntimeError,ValueError):
        return None


def _measure(record,label,layers,reference,rendered,glyphs,characters,paint):
    """固定框内两份图的有效像素须完整、互斥分组，并有可见空白带。"""
    box = record['box']
    if label.get('evidence')!='matched' or label.get('manualReview') or label.get('failure'):
        raise ValueError('Label identity was not verified')
    local = [c for c in glyphs if overlap(c['box'],box)]
    if not local or local!=[c for c in characters if overlap(c['box'],box)]:
        raise ValueError('Missing, ambiguous or unrelated PDF characters')
    a,b,t,g = [np.asarray(im.crop(box),dtype=np.int16) for im in (reference,rendered,*layers)]
    src,dst,text,graphics = [im.min(2)<245 for im in (a,b,t,g)]
    if (not text.any() or not graphics.any() or (text&graphics).any()
            or not np.array_equal(text|graphics,src)):
        raise ValueError('Source ink does not separate into two disjoint layers')

    y,x = np.ogrid[box[1]:box[3],box[0]:box[2]]
    def inside(rect):
        l,u,r,d = rect
        return (x>=math.floor(l))&(x<math.ceil(r))&(y>=math.floor(u))&(y<math.ceil(d))
    framed = inside(label['box'])
    glyph_area = np.zeros(src.shape,dtype=bool)
    for c in local:
        glyph_area |= inside(c['box'])
    # 原标签框与 PDF 实际字框须对可见像素给出一致归属，不能只按颜色分组。
    if not np.array_equal(src&framed,text) or not np.array_equal(dst&framed,dst&glyph_area):
        raise ValueError('Layer or PDF ink disagrees with the fixed label box')
    # 字框内可能另有同色线条。再用 PDF 绘制指令做交叉验证，包含两种来源时拒绝。
    strokes,letters = np.zeros_like(src),np.zeros_like(src)
    for kind,rect in paint or ():
        if not overlap(box,rect):
            continue
        if kind in ('fill-text','stroke-text'):
            letters |= inside(rect)
        elif kind in ('fill-path','stroke-path'):
            strokes |= inside(rect)
        else:
            raise ValueError('Unsupported PDF operation in this region')
    if not np.array_equal(dst&framed,dst&letters) or not np.array_equal(dst&~framed,dst&strokes):
        raise ValueError('Ambiguous or missing PDF drawing evidence')
    if not (dst&framed).any() or not (dst&~framed).any():
        raise ValueError('Missing text or geometry in the export')
    active = src|dst
    letters,wires = active&framed,active&~framed
    gap = max(max(int(u.min()-v.max()),int(v.min()-u.max()))-1
              for u,v in zip(np.where(letters),np.where(wires)))
    if gap<2:
        raise ValueError('No clear blank band separating text from geometry')
    error = np.abs(a-b).sum(2)
    count = int(active.sum())
    total = int(error[active].sum())
    def part(mask):
        n = int(mask.sum())
        delta = int(error[mask].sum())
        return dict(pixels=n,absoluteRgb=delta,shareOfError=delta/total if total else None,
                    contribution=delta/(765*count),meanError=delta/(765*n))
    txt,geo = part(letters),part(wires)
    if not math.isclose(txt['contribution']+geo['contribution'],record['exportError'],rel_tol=0,abs_tol=1e-10):
        raise ValueError('Attribution does not reproduce the original score')
    return dict(status='split',labelId=label['id'],label=label['sourceText'],blankPixels=gap,
                activePixels=count,text=txt,geometry=geo)


def annotate(records,checks,svg,png,ratio,binary,reference,rendered,measured,characters,paint):
    """只向独立对照报告追加说明。无交叠失败框时不进行任何额外渲染。"""
    pending = [r for r in records if not r['exportPassed'] and r.get('nearText')]
    if not pending:
        return
    labels = [r for r in checks if r['kind']=='text']
    try:
        frames = _layers(svg,png,ratio,binary)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        for r in pending:
            r['attribution'] = dict(status='unavailable',reason=str(exc))
        return
    for r in pending:
        try:
            matches = [t for t in labels if t['id'] in r['nearText'] and overlap(t['box'],r['box'])]
            if len(r['nearText'])!=1 or len(matches)!=1 or not r['exportError']:
                raise ValueError('Expected one overlapping label and a nonzero measured error')
            label, = matches
            r['attribution'] = _measure(r,label,frames,reference,rendered,
                                        measured.get(label['id'],()),characters,paint)
        except ValueError as exc:
            r['attribution'] = dict(status='unavailable',reason=str(exc))
