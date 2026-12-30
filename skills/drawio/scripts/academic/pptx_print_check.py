"""Audit a print export against SVG/draw.io and separate reference PNGs, never score the Office editor."""
import argparse
import json
import io
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
import tempfile

from PIL import Image
import pymupdf as fitz
from pptx import Presentation

from editable_pptx import export
from pptx_checks import (WIDTH, HEIGHT, inspect_frame, reference_frame,
                         require_unique_ids, save_crops, slide_bounds)
from pptx_labels import text_sites
from pptx_checks import active_error, REPLICATE_LIMIT
from pptx_evidence import source_evidence, digest
from pptx_control import original_svg
from pptx_face import print_verifiers
from pptx_print import print_svg, validate, binding


def pdf_evidence(doc,record,slide,unit):
    """PDF 仅在内存中按原比例放回检查画布，提取真实字形、脚标与方向，不用于 PNG 计分。"""
    if len(doc)!=1:
        raise ValueError('Expected one page per print PDF')
    page = doc[0]
    ratio = record['aspect']
    if abs(page.rect.width/page.rect.height-ratio)>1e-4*ratio:
        raise ValueError('Print PDF aspect ratio differs from the source canvas')
    if page.get_image_info():
        raise ValueError('Raster content in vector print PDF')
    x,y,w,h = slide_bounds(ratio)
    with fitz.open() as check:
        sheet = check.new_page(width=WIDTH,height=HEIGHT)
        sheet.show_pdf_page(fitz.Rect(x,y,x+w,y+h),doc,0,keep_proportion=False)
        return text_sites(record['labels'],slide,sheet,unit,(WIDTH,HEIGHT),
                          **print_verifiers(page,record['labels']))


def rerender(svg,kind,width=None):
    """核验时重新从真实 SVG 输出，不能只检查可被一起覆盖的同目录清单。"""
    binary = shutil.which('rsvg-convert')
    if not binary:
        raise RuntimeError('Install rsvg-convert to verify the print exports')
    extra = [] if width is None else ['-w',str(width)]
    return subprocess.check_output([binary,*extra,'-f',kind],input=svg,timeout=90)


def visible_page(doc):
    # PDF 的时间、子集编号等可能变化。比较同一画布上的实际可见颜色，同时保留提字检查。
    if len(doc)!=1:
        raise ValueError('Expected one vector PDF page')
    page = doc[0]
    scale = min(WIDTH/page.rect.width,HEIGHT/page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=True)
    return pix.width,pix.height,sha256(pix.samples).digest()


def replay_outputs(base,svg,width):
    """重建 PNG 和 PDF。对 PNG 核对含透明度的全分辨率像素，对 PDF 独立复核可见页。"""
    with Image.open(io.BytesIO(rerender(svg,'png',width))) as expected,Image.open(base.with_suffix('.png')) as actual:
        if (expected.size!=actual.size or expected.convert('RGBA').tobytes()!=actual.convert('RGBA').tobytes()):
            raise ValueError(f'{base.name}: PNG pixels differ from the editable vector replay')
    with fitz.open(stream=rerender(svg,'pdf'),filetype='pdf') as expected,fitz.open(base.with_suffix('.pdf')) as actual:
        if visible_page(expected)!=visible_page(actual):
            raise ValueError(f'{base.name}: PDF pixels differ from the editable vector replay')


def check(ppt,layout,files,folder,output):
    """交叉核实 PPTX、回读 SVG、PNG 固定区域和独立的 PDF 文字。此处不写 selected。"""
    files = [Path(f) for f in files]
    deck = Presentation(ppt)
    record = json.loads((folder/'render.json').read_text(encoding='utf8'))
    scale = record.get('scale')
    if type(scale) not in (int,float):
        raise ValueError('Invalid print scale')
    sizes = validate(layout,len(deck.slides),scale)
    if any(set(p)!={'svg','pdf','png'} for p in record.get('pages',())):
        raise ValueError('A complete print audit requires SVG, PDF and PNG for each page')
    if binding(ppt,layout,folder,scale)!=record:
        raise ValueError('Stale or mixed presentation, canvas or print files. Render again.')
    with tempfile.TemporaryDirectory() as temp:
        # 只有验收器读取原稿，生成器渲染时不接触任何参考内容。
        records = export(files,Path(temp)/'audit.pptx',libreoffice=True)
    if sizes!=[p['canvas'] for p in records]:
        raise ValueError('Wrong canvas sizes or page order')
    # 原 SVG 与独立 PNG 也可能是同名旧稿。交叉检查两者，原生 draw.io 仍以独立 PNG 对照。
    sources = [path for path in files if path.suffix.lower()=='.svg']
    by_hash = {digest(path):path for path in sources}
    unit = deck.slide_width/WIDTH
    output.mkdir(parents=True,exist_ok=False)
    report = dict(renderer='PPTX readback + librsvg',officeAppearanceVerified=False,
                  pptx=record['pptx'],scale=scale,pages=[],inputSha256=source_evidence(records),
                  renderSha256=digest(folder/'render.json'))
    for n,(slide,original,size) in enumerate(zip(deck.slides,records,sizes,strict=True),1):
        base = folder/f'page{n:03}'
        require_unique_ids(slide,n)
        if (len(slide.shapes)!=original['objects'] or
                print_svg(deck,n-1,size,layout['profile'])!=base.with_suffix('.svg').read_bytes()):
            raise ValueError(f'Page {n}: native objects and print SVG do not match')
        ref = original['reference']
        aspect = original['aspect']
        # 允许参考位图栅格化的半像素舍入。后续对照仍须采用源画布比例。
        geometry = {}
        a = reference_frame(ref,aspect,geometry=geometry)
        with Image.open(base.with_suffix('.png')) as png:
            if png.width!=round(size[0]*scale) or abs(png.height-png.width/aspect)>1:
                raise ValueError('Wrong printed PNG size')
        replay_outputs(base,base.with_suffix('.svg').read_bytes(),round(size[0]*scale))
        b = reference_frame(base.with_suffix('.png'),aspect)
        with fitz.open(base.with_suffix('.pdf')) as doc:
            text = pdf_evidence(doc,original,slide,unit)
        row = inspect_frame(a,b,ref,original['endpoints'],unit,wires=original['wires'],
                            curves=original['curves'],text=text)
        row.update(slide=n,source=original['source'],sourcePage=original['page'],
                   referenceGeometry=geometry,objects=len(slide.shapes),
                   fontWarnings=original['fontWarnings'],pdfContainsRaster=False)
        if original['sourceSha256'] in by_hash:
            source = by_hash[original['sourceSha256']]
            raw = rerender(original_svg(source),'png',geometry['referencePixels'][0])
            original_view = reference_frame(io.BytesIO(raw),aspect)
            conflicts = []
            for check in row['checks']:
                value = active_error(a,original_view,check['box'])
                if value is not None and value>REPLICATE_LIMIT:
                    conflicts.append(dict(id=check['id'],error=value))
            row['sourceReferenceConflicts'] = conflicts
            if conflicts:
                row['passed'] = False
                row['sourceReview'] = 'Check the SVG, reference PNG and local font renderer together'
        if original['fontWarnings']:
            row['passed'] = False
        row['pngPixelsWithinLimit'] = all(c['error'] is not None and c['error']<=c['limit']
                                            for c in row['checks'])
        save_crops(a,b,row['checks'],output/'crops',n)
        report['pages'].append(row)
    report['pngPixelsWithinLimit'] = all(p['pngPixelsWithinLimit'] for p in report['pages'])
    report['anonymousCjkMatched'] = sum(c.get('fontProof',{}).get('characters',0)
                                        for p in report['pages'] for c in p['checks'])
    report['registeredCjkMatched'] = sum(c.get('registeredFontProof',{}).get('characters',0)
                                        for p in report['pages'] for c in p['checks'])
    report['passed'] = all(p['passed'] for p in report['pages'])
    (output/'print-qa.json').write_text(
        json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf8')
    return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ppt',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('sources',nargs='+',type=Path)
    parser.add_argument('--canvas',type=Path)
    args = parser.parse_args()
    layout = json.loads((args.canvas or args.ppt.with_name('canvas.json')).read_text('utf8'))
    result = check(args.ppt,layout,args.sources,args.folder,args.output)
    print('PNG pixels within limit:',result['pngPixelsWithinLimit'])
    print('Combined print checks:',result['passed'])
    print('Inspect print-qa.json for per-label and manual checks. Office rendering is separate.')
    raise SystemExit(0 if result['passed'] else 1)
