"""Read-only, manifest-scoped checks on final academic figure exports."""
import base64, collections, html, io, json, math, re, subprocess, sys, zlib
from pathlib import Path
from urllib.parse import unquote
import xml.etree.ElementTree as ET

CHECKS = ('font-fidelity','text-clearance','publication-scale','render-consistency','editability')


def render(path, width=None):
    from PIL import Image
    if path.suffix.lower() == '.pdf':
        import fitz
        with fitz.open(path) as doc:
            if len(doc) != 1:
                raise ValueError('Export one page first')
            page = doc[0]
            scale = width / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    elif path.suffix.lower() == '.svg':
        data = subprocess.check_output(['rsvg-convert','-w',str(width),str(path)], timeout=60)
        im = Image.open(io.BytesIO(data))
    else:
        im = Image.open(path)
    bg = Image.new('RGB', im.size, 'white')
    bg.paste(im, mask=im.convert('RGBA').getchannel('A'))
    return bg


def region(im, box):
    x,y,r,b = box
    if not (0 <= x < r <= im.width and 0 <= y < b <= im.height):
        raise ValueError(f'Invalid crop {box} on {im.size}')
    return im.crop(box)


REPLICATE_LIMIT = .035


def active_error(reference, candidate, box):
    """相同画布、相同区域的 RGB 差异。空白对空白不能证明有内容通过了检查。"""
    import numpy as np
    if reference.size != candidate.size:
        raise ValueError('Render size mismatch')
    a,b = [np.asarray(region(i,box),dtype=np.int16) for i in (reference,candidate)]
    active = (a.min(2)<245)|(b.min(2)<245)
    return float(abs(a-b)[active].mean()/255) if active.any() else None


def ink(im, item):
    import numpy as np
    from PIL import ImageColor
    # 将抗锯齿像素投影到背景和字色之间，保留笔画边缘的部分覆盖率。
    a = np.asarray(region(im,item['box']),dtype=float)
    bg = np.array(ImageColor.getrgb(item.get('bg','#fff')),float)
    v = np.array(ImageColor.getrgb(item.get('fg','#000')),float) - bg
    if not v.any():
        raise ValueError('Indistinguishable foreground')
    return np.clip(((a-bg) @ v) / (v @ v),0,1)


def contrast(pair):
    from PIL import ImageColor
    def luminance(color):
        rgb = [c/255 for c in ImageColor.getrgb(color)]
        return sum(w*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4)
                   for c,w in zip(rgb,(.2126,.7152,.0722)))
    lo,hi = sorted(map(luminance,pair))
    return (hi+.05)/(lo+.05)


def labels(path):
    root = ET.parse(path).getroot()
    if root.tag == 'mxfile':
        pages = root.findall('diagram')
        if len(pages)!=1:
            raise ValueError('Expected one draw.io page')
        page = pages[0]
        if len(page):
            root = page[0]
        else:
            raw = zlib.decompress(base64.b64decode(page.text),-15)
            root = ET.fromstring(unquote(raw.decode()))
    if root.tag != 'mxGraphModel':
        raise ValueError('Invalid diagram')
    for cell in root.iter('mxCell'):
        if cell.get('visible')=='0':
            continue
        text = cell.get('value','')
        if 'html=1' in cell.get('style',''):
            text = html.unescape(re.sub('<[^>]+>','',text))
        if text.strip():
            yield ''.join(text.split())


def check(kind, spec, mode, base, emit):
    def path(key):
        return base/spec[key]
    if kind == 'editability':
        have = collections.Counter(labels(path('source')))
        need = collections.Counter(''.join(t.split()) for t in spec['labels'])
        if not need or '' in need:
            raise ValueError('Supply exact nonempty labels')
        emit('native labels',not (need-have),missing=dict(need-have),found=have.total())
    elif kind == 'publication-scale':
        root = ET.parse(path('svg')).getroot()
        width = float(root.attrib['viewBox'].replace(',',' ').split()[2])
        pt = spec['widthMm']*72/25.4/width
        if not math.isfinite(pt) or pt<=0:
            raise ValueError('Invalid publication scale')
        # 只接受明确的用户单位。继承样式或缩放变换必须另行核实。
        def number(s):
            return float(s.removesuffix('px'))
        sizes,dashes,dividers = [],[],[]
        for el in root.iter():
            if el.tag.split('}')[-1] in ('text','tspan') and el.text and el.text.strip():
                sizes.append(number(el.attrib['font-size'])*pt)
            if el.get('stroke-dasharray','none')!='none':
                group = dividers if el.get('id') in spec.get('dividerIds',[]) else dashes
                group.append(number(el.attrib['stroke-width'])*pt)
            if re.search('scale|matrix',el.get('transform','')) or el.tag.endswith('}style') or re.search('font-size|stroke-width|stroke-dasharray',el.get('style','')):
                raise ValueError('Flatten SVG scale and styles first')
        if spec.get('dividerIds'):
            limit = spec.get('minDividerPt',.5)
            emit('dividerPt',len(dividers)==len(spec['dividerIds']) and min(dividers)>=limit,
                 minimum=min(dividers,default=None),limit=limit,count=len(dividers))
        for key,vals,limit in [('fontPt',sizes,spec.get('minFontPt',8)),
                               ('dashPt',dashes,spec.get('minDashPt',.6))]:
            if key=='dashPt' and not vals and not spec.get('requireDash'):
                continue
            emit(key,bool(vals) and min(vals)>=limit,minimum=min(vals,default=None),limit=limit,count=len(vals))
        for pair in spec['pairs']:
            ratio = contrast(pair)
            emit(str(pair),ratio>=spec.get('minContrast',4.5),contrast=ratio)
        if not spec['pairs']:
            raise ValueError('No contrast samples')
    elif kind == 'render-consistency':
        import numpy as np
        ref = render(path('png'))
        for other in spec['exports']:
            target = base/other
            if target.samefile(path('png')):
                raise ValueError('Self comparison')
            im = render(target,ref.width)
            if abs(im.height*ref.width/im.width-ref.height)>max(2,ref.height*.002):
                emit(other,False,error='aspect mismatch')
                continue
            im = im.resize(ref.size)
            for box in [[0,0,*ref.size],*spec.get('boxes',[])]:
                error = active_error(ref,im,box)
                limit = spec.get('maxError',REPLICATE_LIMIT if mode=='replicate' else .05)
                emit(target.name+str(box),error is not None and error<=limit,error=error,limit=limit)
    else:
        import numpy as np
        im = render(path('png'))
        if kind=='font-fidelity':
            if 'pdfFonts' in spec:
                import fitz
                with fitz.open(path('pdf')) as doc:
                    fonts = {f[3].split('+')[-1] for page in doc for f in page.get_fonts()}
                for font in spec['pdfFonts']:
                    emit(font,font in fonts,available=sorted(fonts))
            ref = render(path('reference'))
            if im.size!=ref.size or path('reference').samefile(path('png')):
                raise ValueError('Use independent aligned crops at equal resolution')
        if not spec['regions']:
            raise ValueError('No regions')
        for item in spec['regions']:
            a = ink(im,item)
            y,x = np.where(a>.4)
            if not x.size:
                emit(item['name'],False,error='empty ink')
                continue
            if kind=='text-clearance':
                gaps = [int(x.min()),int(y.min()),int(a.shape[1]-1-x.max()),int(a.shape[0]-1-y.max())]
                need = item['minLTRB']
                if len(need)!=4 or min(need)<0:
                    raise ValueError('Invalid margins')
                emit(item['name'],all(i>=j for i,j in zip(gaps,need)),gaps=gaps,required=need)
            else:
                b = ink(ref,item)
                if b.max()<=.4:
                    raise ValueError('Empty reference')
                delta = float(a.sum()/b.sum()-1)
                shape = float(abs(a-b).sum()/b.sum())
                limit = spec.get('maxInkDelta',.06 if mode=='replicate' else .1)
                bound = spec.get('maxShapeError',.25)
                emit(item['name'],abs(delta)<=limit and shape<=bound,inkDelta=delta,shapeError=shape,
                     maxInkDelta=limit,maxShapeError=bound)


def main(only=None):
    rows = []
    try:
        file = Path(sys.argv[1])
        data = json.loads(file.read_text(encoding='utf-8'))
        mode = data['mode']
        if mode not in ('replicate','refine','publication') or set(data)-set(CHECKS)-{'mode'}:
            raise ValueError('Unknown mode or check')
        for kind in ([only] if only else CHECKS):
            if not only and kind not in data:
                continue
            def emit(name,ok,**fields):
                rows.append(dict(check=kind,name=name,ok=bool(ok),**fields))
            start = len(rows)
            try:
                check(kind,data[kind],mode,file.parent,emit)
                if start==len(rows):
                    raise ValueError('No measurements')
            except Exception as exc:
                emit('unverified',False,error=str(exc))
        if not rows:
            raise ValueError('Empty scope')
        print(json.dumps(dict(mode=mode,results=rows,unchecked=[k for k in CHECKS if not any(
            r['check']==k for r in rows)]),ensure_ascii=False,indent=2,allow_nan=False))
        return int(not all(r['ok'] for r in rows))
    except Exception as exc:
        print(json.dumps(dict(error=str(exc))))
        return 2

if __name__=='__main__':
    sys.exit(main())
