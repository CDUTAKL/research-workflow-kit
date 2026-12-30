"""Check SVG / PNG agreement in the current environment before native layout."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image
from pptx import Presentation

from editable_pptx import export
from pptx_checks import WIDTH, HEIGHT, REPLICATE_LIMIT, inspect_frame, reference_frame
from pptx_evidence import source_evidence
from pptx_labels import source_regions, bounds


def on_paper(image):
    """按同一白纸合成。透明区里藏的 RGB、压缩参数和 PNG 元数据不能算成字体差异。"""
    paper = Image.new('RGB',image.size,'white')
    color = image.convert('RGBA')
    paper.paste(color,mask=color.getchannel('A'))
    return paper


def compare_pixels(reference,raw):
    """原尺寸留证。不同宽高时不能把图缩放后宣布像素一致。"""
    with Image.open(reference) as a, Image.open(io.BytesIO(raw)) as b:
        if b.format!='PNG':
            raise ValueError('Source replay did not produce a PNG')
        expected,actual = on_paper(a),on_paper(b)
    changes = None
    if expected.size==actual.size:
        changes = int(np.count_nonzero(np.any(np.asarray(expected)!=np.asarray(actual),axis=2)))
    return dict(referenceSize=list(expected.size),renderSize=list(actual.size),
                referenceRgbSha256=sha256(expected.tobytes()).hexdigest(),
                renderRgbSha256=sha256(actual.tobytes()).hexdigest(),
                changedPixels=changes,pixelIdentical=changes==0)


def replay(svg,reference,aspect,binary):
    """复现参考 PNG 的宽度，保持源比例。必须先由 original_svg 检查自含矢量输入。"""
    with Image.open(reference) as image:
        w,h = image.size
        if w*h>32000000 or max(w,h)>32768:
            raise ValueError('Use a reference image within 32 MP and 32768 px per side')
    raw = subprocess.check_output([binary,'-f','png','-w',str(w)],input=svg,timeout=90)
    return compare_pixels(reference,raw),reference_frame(io.BytesIO(raw),aspect)


def regions(labels,unit):
    """用与正式 PDF 审核相同的原稿固定框。这里还没有桌面 PDF，不能提前判定字族或字序。"""
    rows = []
    for label in labels:
        parts = source_regions(label,unit,(WIDTH,HEIGHT))
        rows.append(dict(kind='text',sourceLabel=label['id'],box=bounds([p['box'] for p in parts])))
        for part in parts:
            if part['shift']:
                rows.append(dict(kind='superscript' if part['shift']>0 else 'subscript',
                                 sourceLabel=label['id'],box=part['box']))
    return rows


def run(sources):
    from pptx_control import original_svg
    binary = shutil.which('rsvg-convert')
    if not binary:
        raise RuntimeError('Install rsvg-convert to repeat the reference render')
    if not sources:
        raise ValueError('Expected at least one source SVG and its companion PNG')
    # 只使用转换器计算的预定位置。临时文件既不传给 Office，也不交付或评为合格。
    vectors = [original_svg(path) for path in sources]
    with tempfile.TemporaryDirectory() as tmp:
        deck = Path(tmp)/'geometry.pptx'
        manifest = export(sources,deck,libreoffice=True)
        unit = Presentation(deck).slide_width/WIDTH
    result = dict(diagnosticOnly=True,limit=REPLICATE_LIMIT,inputSha256=source_evidence(manifest),
                  pages=[],renderer=subprocess.check_output([binary,'--version'],text=True,
                                                           timeout=10).splitlines()[0])
    for path,svg,sheet in zip(sources,vectors,manifest,strict=True):
        ref,aspect = sheet['reference'],sheet['aspect']
        a = reference_frame(ref,aspect)
        meta,b = replay(svg,ref,aspect,binary)
        row = inspect_frame(a,b,ref,sheet['endpoints'],unit,wires=sheet['wires'],
                            curves=sheet['curves'],text=regions(sheet['labels'],unit))
        details = [dict(id=c['id'],kind=c['kind'],box=c['box'],sourceLabel=c.get('sourceLabel'),
                        error=c['error']) for c in row['checks']]
        conflicts = [c['id'] for c in details if c['error'] is None or c['error']>REPLICATE_LIMIT]
        result['pages'].append(dict(source=path.name,checks=details,conflicts=conflicts,
                                    fontWarnings=sheet['fontWarnings'],**meta))
    # 即使没有达到均差门槛，也可能有字重或抗锯齿差异。原尺寸和区域诊断分别保留。
    result['pixelIdentical'] = all(p['pixelIdentical'] for p in result['pages'])
    result['reviewNeeded'] = any(p['conflicts'] or p['fontWarnings'] for p in result['pages'])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('sources',nargs='+',type=Path)
    args = parser.parse_args(argv)
    data = run(args.sources)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
    for p in data['pages']:
        print(p['source'],'changed pixels:',p['changedPixels'],'regions to review:',len(p['conflicts']))
    return int(data['reviewNeeded'])


if __name__=='__main__':
    raise SystemExit(main())
