"""Measure a separate SVG → PDF rasterization control. Never replace a check or select a deck."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import unicodedata
import shutil
import subprocess

from lxml import etree as ET
from PIL import Image
import pymupdf as fitz

from pptx_checks import WIDTH, HEIGHT, REPLICATE_LIMIT, active_error, reference_frame, slide_bounds
from pptx_labels import CJK, match, pdf_chars, visible
from pptx_mx import xml
from pptx_evidence import digest, verify_native, verify_sources
from pptx_refine import overlap


def original_svg(source):
    """通过标准输入渲染原图，不跟随外链、不处理位图或实体。"""
    if source.suffix.lower()!='.svg' or source.stat().st_size>16000000:
        raise ValueError('The control requires self-contained SVG sources')
    root = xml(source.read_bytes())
    if ET.QName(root).localname!='svg' or root.getroottree().docinfo.doctype:
        raise ValueError('Expected SVG without a doctype')
    for node in root.iter():
        if not isinstance(node.tag,str):
            continue
        if ET.QName(node).localname in ('script','image','foreignObject','style','feImage') or any(
                ET.QName(key).localname=='base' or
                re.search(r'''\burl\s*\((?!\s*['"]?#)''',val,re.I) or
                (ET.QName(key).localname=='href' and not val.startswith('#'))
                for key,val in node.attrib.items()):
            raise ValueError('Use plain vector SVG with explicit fonts and no external resources')
    return ET.tostring(root,encoding='utf8')


def align(doc,container,ratio):
    if len(doc)!=1 or doc[0].get_image_info() or abs(doc[0].rect.width/doc[0].rect.height-ratio)>1e-4*ratio:
        raise ValueError('Expected one self-contained vector page at the source aspect ratio')
    x,y,w,h = slide_bounds(ratio)
    sheet = container.new_page(width=WIDTH,height=HEIGHT)
    sheet.show_pdf_page(fitz.Rect(x,y,x+w,y+h),doc,0,keep_proportion=False)
    return sheet


def origins(page,checks,*,chars=None):
    """通过文字、阅读顺序及原始位置匹配同名标签。模棱两可时保留空值。"""
    if chars is None:
        chars = pdf_chars(page,(WIDTH,HEIGHT))
    text = ''.join(c['c'] for c in chars)
    index = defaultdict(list)
    for i,ch in enumerate(text):
        index[ch].append(i)
    found,used = {},set()
    for row in checks:
        if row['kind']!='text' or not visible(row['sourceText']):
            continue
        subset,unclear = match(visible(row['sourceText']),row['box'],chars,text,index,used)
        if subset and not unclear:
            found[row['id']] = subset
    return found


def outside(glyphs,box):
    x,y,r,b = box
    return [dict(index=i+1,character=c['c'],center=[round((l+h)/2,3),round((t+e)/2,3)])
            for i,c in enumerate(glyphs) for l,t,h,e in [c['box']]
            if not (x<=(l+h)/2<=r and y<=(t+e)/2<=b)]


def symbol_faces(expected,actual):
    """符号可能单独回退。只比较可辨认的实际 PDF 字族，不凭子集编号猜字体。"""
    changes = []
    for i,(a,b) in enumerate(zip(expected,actual,strict=True),1):
        if a['c']!=b['c'] or not unicodedata.category(a['c'][0]).startswith(('P','S')):
            continue
        left,right = (g['font'].split('+')[-1] for g in (a,b))
        if left==right or any(re.match(r'^(CairoFont-|Type3|Unnamed)',f) for f in (left,right)):
            continue
        changes.append(dict(index=i,character=a['c'],originalFont=left,exportFont=right))
    return changes


def glyph_probes(reference,export,original,box):
    """给标点、数学符号及原稿本身越界的字单列诊断。严禁把诊断框写回验收框。"""
    overflow = {c['index'] for c in outside(original,box)}
    probes = []
    for index,glyph in enumerate(original,1):
        ch = glyph['c']
        if index not in overflow and not unicodedata.category(ch[0]).startswith(('P','S')):
            continue
        left,top,right,bottom = glyph['box']
        # 仅由原图的 PDF 字形位置确定，含 1 像素抗锯齿边缘。字框可能与邻字相交。
        crop = [max(0,math.floor(left)-1),max(0,math.floor(top)-1),
                min(WIDTH,math.ceil(right)+1),min(HEIGHT,math.ceil(bottom)+1)]
        value = None
        if crop[2]>crop[0] and crop[3]>crop[1]:
            value = active_error(reference,export,crop)
        probes.append(dict(character=ch,index=index,sourceBox=crop,activeRgbError=value,
                           originalCenterOutside=index in overflow))
    return probes


def analyze(source,row,pdf,index=None,*,split_overlaps=False):
    """绕开幻灯片，直接渲染原 SVG 的 PDF。控制组不参与试排、验收或选版。"""
    if row['source']!=source.name or row.get('reference')!=source.with_suffix('.png').name:
        raise ValueError('Supply the SVG files in the same order as the QA report')
    reference = source.with_suffix('.png')
    with Image.open(reference) as im:
        ratio = row.get('referenceGeometry',{}).get('sourceAspect',im.width/im.height)
    binary = shutil.which('rsvg-convert')
    if not binary:
        raise RuntimeError('Install rsvg-convert to run the SVG control')
    svg = original_svg(source)
    raw = subprocess.check_output([binary,'-f','pdf'],input=svg,timeout=90)
    checks = row['checks']
    with fitz.open(stream=raw,filetype='pdf') as control,fitz.open() as temp,fitz.open(pdf) as actual:
        page = align(control,temp,ratio)
        pix = page.get_pixmap()
        glyphs = origins(page,checks)
        exported = actual[index] if index is not None else align(actual,temp,ratio)
        characters = pdf_chars(exported,(WIDTH,HEIGHT))
        measured = origins(exported,checks,chars=characters)
        if split_overlaps:
            from pptx_attribution import annotate, pdf_ink
            failed_wire = any(not c['passed'] and ('line' in c or 'directions' in c) for c in checks)
            paint = pdf_ink(exported) if failed_wire else ()
        # 这份对照常常在验收后单独生成。先复算真实导出图的固定框，禁止混入另一轮的图片。
        if index is None:
            rerender = reference_frame(pdf.with_suffix('.png'),ratio)
        else:
            scale = WIDTH/exported.rect.width
            view = exported.get_pixmap(matrix=fitz.Matrix(scale,scale))
            rerender = Image.frombytes('RGB',(view.width,view.height),view.samples).resize((WIDTH,HEIGHT))
    a = reference_frame(reference,ratio)
    b = Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    result = []
    for item in checks:
        box,key = item['box'],item['id']
        if item['limit']!=REPLICATE_LIMIT:
            raise ValueError('Unexpected threshold in QA report')
        replay = active_error(a,rerender,box)
        if item['error']!=replay and (item['error'] is None or replay is None or
                not math.isclose(item['error'],replay,abs_tol=1e-10,rel_tol=0)):
            raise ValueError(f'{source.name} / {key}: export, reference PNG or renderer differs from QA')
        value = active_error(a,b,box)
        rec = dict(id=key,kind=item['kind'],box=box,originalViaPdf=value,
                   aboveLimit=None if value is None else value>item['limit'],
                   exportError=item['error'],exportPassed=item['passed'])
        if item.get('failure') or item.get('manualReview'):
            rec['review'] = item.get('failure') or item.get('manualReview')
        if item['kind']=='text':
            label = item['sourceText']
            rec.update(text=label,originDistancePx=None,rotated=item.get('baselineAxis')=='x',
                       mixed=bool(CJK.search(label) and re.search(r'[A-Za-z0-9]',label)))
            if key in glyphs:
                rec['originalCentersOutside'] = outside(glyphs[key],box)
                rec['symbolProbes'] = glyph_probes(a,rerender,glyphs[key],box)
                if key in measured:
                    rec['originDistancePx'] = [
                        round(math.hypot(p['x']-q['x'],p['y']-q['y']),4)
                        for p,q in zip(glyphs[key],measured[key],strict=True)]
                    rec['exportCentersOutside'] = outside(measured[key],box)
                    rec['symbolFontChanges'] = symbol_faces(glyphs[key],measured[key])
        if 'line' in item or 'directions' in item:
            rec['nearText'] = [r['id'] for r in checks if r['kind']=='text' and overlap(box,r['box'])]
        result.append(rec)
    if split_overlaps:
        annotate(result,checks,svg,reference,ratio,binary,a,rerender,measured,characters,paint)
    return dict(source=source.name,exportPagePassed=row['passed'],checks=result)


def summarize(pages):
    """相同一页可以有多个失败点。保留每类分母，禁止把局部比例折算成整图通过率。"""
    totals = {}
    def add(group,check):
        stat = totals.setdefault(group,dict(total=0,exportPassed=0,controlAboveLimit=0,
                                            controlUnmeasurable=0,bothFailed=0))
        flag = check['aboveLimit']
        stat['total'] += 1
        stat['exportPassed'] += int(check['exportPassed'])
        stat['controlAboveLimit'] += int(flag is True)
        stat['controlUnmeasurable'] += int(flag is None)
        stat['bothFailed'] += int(not check['exportPassed'] and flag is True)
    for page in pages:
        for c in page['checks']:
            kind = c['kind']
            add(kind,c)
            if kind=='text' and c.get('mixed'):
                add('mixedRotated' if c['rotated'] else 'mixedHorizontal',c)
            if kind in ('start','end','start-center','end-center'):
                add('endpointRegions',c)
    return dict(pages=len(pages),exportPagesPassingAllChecks=sum(p['exportPagePassed'] for p in pages),
                byKind=totals)


def compare_native(prior,current,*,reports=None):
    """同区域逐一比较，新过线不能抵消另一个框的退步。只比较已回放的原生证据。"""
    lost,gained,page_losses,worse = [],[],[],[]
    if not prior or len(prior)!=len(current):
        raise ValueError('Cannot compare different page counts')
    for index,(a,b) in enumerate(zip(prior,current,strict=True),1):
        if (a['source']!=b['source'] or not a['checks'] or len(a['checks'])!=len(b['checks'])):
            raise ValueError(f'Page {index}: different sources or region counts')
        if a['exportPagePassed'] and not b['exportPagePassed']:
            page_losses.append(index)
        seen = set()
        for x,y in zip(a['checks'],b['checks'],strict=True):
            if x['id'] in seen or any(x.get(k)!=y.get(k) for k in ('id','kind','box','text')):
                raise ValueError(f'Page {index}: cannot compare changed regions')
            seen.add(x['id'])
            record = dict(slide=index,id=x['id'],kind=x['kind'],
                          before=x['exportError'],after=y['exportError'])
            if x['exportPassed']!=y['exportPassed']:
                (lost if x['exportPassed'] else gained).append(record)
            if (x['exportError'] is not None and
                    (y['exportError'] is None or y['exportError']>x['exportError'])):
                worse.append(record)
    # 选中的可能是较早的一轮。符号、连线或回退检查也能否决逐框合格的末轮。
    # 两个状态分别比较，不能把此前就没有入选文件的情况误报为退步。
    lost_selection = lost_round = False
    if reports is not None:
        before,after = reports
        lost_selection = before['selected'] is not None and after['selected'] is None
        lost_round = before['rounds'][-1]['passed'] and not after['rounds'][-1]['passed']
    return dict(preserved=not (lost or page_losses or lost_selection or lost_round),
                lostSelection=lost_selection,lostRoundPass=lost_round,lostPages=page_losses,
                lost=lost,gained=gained,increasedError=worse)


def run(report,output,sources,*,print_folder=None,split_overlaps=False,previous=None):
    old = json.loads(report.read_text(encoding='utf8'))
    if report.name=='qa.json' and not print_folder:
        step = old['rounds'][-1]
        verify_native(report.parent,step)
        rows = step['pages']
        inputs = [(report.parent/f"round{int(step['round'])}.pdf",i) for i in range(len(rows))]
    elif report.name=='print-qa.json' and print_folder:
        rows = old['pages']
        stamp = json.loads((print_folder/'render.json').read_text(encoding='utf8'))
        if (old.get('renderSha256')!=digest(print_folder/'render.json')
                or old['pptx']!=stamp['pptx'] or old['scale']!=stamp['scale'] or
                len(rows)!=len(stamp['pages'])):
            raise ValueError('Presentation or export scale differs from QA')
        inputs = [(print_folder/f'page{i+1:03}.pdf',None) for i in range(len(rows))]
        for (pdf,_),hashes in zip(inputs,stamp['pages'],strict=True):
            for ext in ('png','svg','pdf'):
                if sha256(pdf.with_suffix('.'+ext).read_bytes()).hexdigest()!=hashes.get(ext):
                    raise ValueError(f'Stale print file for {pdf.stem}, differs from QA')
    else:
        raise ValueError('Pass qa.json, or print-qa.json with --print-folder')
    verify_sources(old.get('inputSha256'),sources,pages=rows)
    pages = [analyze(src,row,*pair,split_overlaps=split_overlaps)
             for src,row,pair in zip(sources,rows,inputs,strict=True)]
    data = dict(diagnosticOnly=True,limit=REPLICATE_LIMIT,pages=pages,summary=summarize(pages),
                sourceRenderer=old['renderer'],round=None if print_folder else step['round'])
    if previous:
        if print_folder or previous.name!='qa.json':
            raise ValueError('Only two native QA reports can be compared')
        before = json.loads(previous.read_text(encoding='utf8'))
        prior = before['rounds'][-1]
        if old['renderer']!=before['renderer'] or before.get('errors') or old.get('errors'):
            raise ValueError('Require two completed runs of the same renderer')
        verify_sources(before.get('inputSha256'),sources,pages=prior['pages'])
        verify_native(previous.parent,prior)
        file = previous.parent/f"round{int(prior['round'])}.pdf"
        earlier = [analyze(src,row,file,index)
                   for index,(src,row) in enumerate(zip(sources,prior['pages'],strict=True))]
        data['comparison'] = dict(compare_native(earlier,pages,reports=(before,old)),
                                  priorReportSha256=digest(previous),reportSha256=digest(report))
    with output.open('x',encoding='utf8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('sources',nargs='+',type=Path)
    parser.add_argument('--print-folder',type=Path)
    parser.add_argument('--split-overlaps',action='store_true',
                        help='Diagnose failed wire checks intersecting a text label when layers are separable')
    parser.add_argument('--previous',type=Path,
                        help='Recheck another bound native qa.json and fail on any lost pass')
    args = parser.parse_args()
    result = run(args.report,args.output,args.sources,print_folder=args.print_folder,
                 split_overlaps=args.split_overlaps,previous=args.previous)
    print(json.dumps(result['summary'],ensure_ascii=False,indent=2))
    print('Diagnostic only. Comparison thresholds, statuses and files are unchanged.')

    if args.previous:
        cmp = result['comparison']
        print('Newly passed:',len(cmp['gained']),'Lost:',len(cmp['lost']),
              'Pages no longer passing:',cmp['lostPages'],
              'Lost selection:',cmp['lostSelection'],'Lost final round pass:',cmp['lostRoundPass'])
        if not cmp['preserved']:
            raise SystemExit(1)
