"""Run the same active RGB test on the final slide and on each connection end."""
import json
import math
import sys
from pathlib import Path

from PIL import Image
from pptx_curve import curve_sites

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qa'))
from figure_qa import active_error, REPLICATE_LIMIT

WIDTH, HEIGHT = 1920, 1080


def require_unique_ids(slide, number):
    """保证每个 ID 都只指向当前页的一个对象，包括根组和自由图元。"""
    seen = set()
    for node in slide.shapes._spTree.xpath('.//p:cNvPr'):
        key = node.get('id','')
        if not key.isdigit():
            raise ValueError(f'Invalid shape ID on slide {number}')
        if int(key) in seen:
            raise ValueError(f'Duplicate shape ID {key} on slide {number}. Re-export from the source.')
        seen.add(int(key))


def endpoint_boxes(entries, emu):
    """同时检查端点内侧与端点两侧。无箭头的连接也要检查，才能发现漏画。"""
    for entry in entries:
        x, y = (v/emu for v in entry['point'])
        dx, dy = entry['toward'][0]/emu-x, entry['toward'][1]/emu-y
        distance = math.hypot(dx,dy)
        if distance <= 0 or not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            raise ValueError('Connector outside slide or no direction')
        # 原检查区域覆盖线段内侧。refX=0 的箭头可能全部伸向外侧，
        # 所以每个端点还要独立检查居中框，不能根据已导出的标记猜测需不需要。
        for kind, offset in ((entry['side']+'-center', 0), (entry['side'], 23)):
            cx, cy = round(x+offset*dx/distance), round(y+offset*dy/distance)
            yield kind, [max(0,cx-23), max(0,cy-23), min(WIDTH,cx+23), min(HEIGHT,cy+23)]



def connection_sites(wires, emu):
    """按源线段找弯点和分叉候选。几何相交不能独自证明电路或模型相连。"""
    segments = []
    contacts = {}
    for wire in wires:
        for index, (a,b) in enumerate(wire['segments'],1):
            # 坐标保留在 EMU，不能先舍入成像素，否则相邻但有缝隙的两条线会粘合。
            for p in (a,b):
                contacts.setdefault(p,set()).add(len(segments))
            segments.append((a,b,wire,index))
    def delta(a,b):
        return b[0]-a[0], b[1]-a[1]
    def cross(a,b):
        return a[0]*b[1]-a[1]*b[0]
    def payload(kind, point, indices):
        x,y = (round(v/emu) for v in point)
        directions = []
        for index in sorted(indices):
            a,b,wire,n = segments[index]
            directions.append({'line':wire['id'], 'object':wire['object'], 'segment':n,
                               'from':[round(v/emu,2) for v in a], 'to':[round(v/emu,2) for v in b],
                               'markedEnds':[side for side in wire['marked'] if
                                             n == (1 if side=='start' else len(wire['segments']))]})
        return {'kind':kind, 'point':[x,y], 'directions':directions,
                'box':[max(0,x-23),max(0,y-23),min(WIDTH,x+23),min(HEIGHT,y+23)]}

    # 只比较横向范围重叠的线段。内部相交不自动生成节点，交叉与分叉分别记账。
    order = sorted(range(len(segments)), key=lambda i:min(p[0] for p in segments[i][:2]))
    crossings = {}
    for pos,i in enumerate(order):
        a,b = segments[i][:2]
        d = delta(a,b)
        for next_pos in range(pos+1,len(order)):
            j = order[next_pos]
            c,e = segments[j][:2]
            if min(c[0],e[0]) > max(a[0],b[0]):
                break
            v = delta(c,e)
            divisor = cross(d,v)
            if not divisor:
                continue
            t,u = cross(delta(a,c),v)/divisor, cross(delta(a,c),d)/divisor
            if 0 <= t <= 1 and 0 <= u <= 1:
                point = (round(a[0]+d[0]*t), round(a[1]+d[1]*t))
                target = contacts if point in contacts else crossings
                target.setdefault(point,set()).update((i,j))
    for point,indices in contacts.items():
        rays = {round(math.atan2(*delta(point,p)[::-1]),6)
                for i in indices for p in segments[i][:2] if p != point}
        if len(rays) >= 3:
            yield payload('branch' if len(rays)==3 else 'ambiguous', point,indices)
        elif len(rays)==2 and abs(abs(max(rays)-min(rays))-math.pi) > 1e-5:
            yield payload('bend',point,indices)
    for point,indices in crossings.items():
        yield payload('crossing',point,indices)
    # 端点内侧各查 46 像素。长直段还应覆盖中间部分，避免漏掉断线。
    for i,(a,b,wire,n) in enumerate(segments):
        distance = math.dist(a,b)/emu
        if distance <= 46:
            continue
        count = math.ceil(distance/40)
        for k in range(1,count):
            yield payload('interior',tuple(x+(y-x)*k/count for x,y in zip(a,b)),[i])


def save_crops(reference, rendered, checks, output, slide):
    """失败或需人工确认时，保存原图与实际 PDF 的同框裁片，避免按截图猜测。"""
    for item in checks:
        if item['passed'] and not item.get('manualReview'):
            continue
        root = Path(output)
        root.mkdir(parents=True,exist_ok=True)
        for key, image in [('referenceCrop',reference), ('renderedCrop',rendered)]:
            name = f"page{slide:03}-{item['id']}-{key}.png"
            image.crop(item['box']).save(root/name)
            item[key] = f'{root.name}/{name}'


def slide_bounds(aspect):
    """原生对象与参考图统一由源画布决定取整和居中，不能各算一个缩放比。"""
    if not math.isfinite(aspect) or aspect <= 0:
        raise ValueError('Invalid source aspect')
    scale = .965*min(WIDTH/aspect, HEIGHT)
    w,h = round(aspect*scale),round(scale)
    if min(w,h) < 1:
        raise ValueError('Source is too thin for slide comparison')
    return (WIDTH-w)//2,(HEIGHT-h)//2,w,h


def reference_frame(ref, aspect, *, geometry=None):
    with Image.open(ref) as original:
        src = original.convert('RGBA')
    actual = src.width/src.height
    ratio = actual if aspect is None else aspect
    x,y,w,h = slide_bounds(ratio)
    # 以一边为基准，另一边栅格化时可向上或向下取整。整像素及以上偏差
    # 可能来自裁剪或画幅变化，不能靠强制拉伸参考图取得通过结果。
    dx,dy = src.width-ratio*src.height,src.height-src.width/ratio
    error = min(abs(dx),abs(dy))
    if error >= 1-1e-9:
        raise ValueError(f'Source and reference aspect mismatch on {ref}: {src.size}, '
                         f'source ratio {ratio:.9g}, deviation {error:.6g} px; check cropping')
    if geometry is not None:
        geometry.update(referencePixels=list(src.size), sourceAspect=aspect,
                        offset=[x,y], size=[w,h], rasterDeviationPx=error,
                        mode='rounded-raster' if error>1e-9 else 'exact',
                        originalFrame=list(slide_bounds(actual)))
    frame = Image.new('RGB',(WIDTH,HEIGHT),'white')
    image = src.resize((w,h),Image.Resampling.LANCZOS)
    frame.paste(image, (x,y), image)
    return frame


def inspect_frame(reference, rendered, ref, entries, emu, *, wires=(), curves=(), text=()):
    boxes = [{'kind':'page','box':[0,0,WIDTH,HEIGHT]}, *connection_sites(wires,emu),
             *curve_sites(curves,emu,WIDTH,HEIGHT), *text]
    for entry in entries:
        for kind, box in endpoint_boxes([entry],emu):
            boxes.append({'kind':kind, 'box':box, 'line':entry.get('line'), 'object':entry.get('object')})
    # 可附加文字、分叉点等局部框；额外框不得替换自动检测或改变通过阈值。
    sidecar = Path(ref).with_suffix('.regions.json')
    if sidecar.is_file():
        data = json.loads(sidecar.read_text(encoding='utf8'))
        if not isinstance(data,list) or not data:
            raise ValueError(f'Expected a nonempty list of region boxes in {sidecar}')
        for box in data:
            if not isinstance(box,list) or len(box)!=4 or any(type(i) != int for i in box):
                raise ValueError(f'Invalid region {box}')
            boxes.append({'kind':'manual', 'box':box})
    manual = []
    for index, item in enumerate(boxes,1):
        error = active_error(reference, rendered, item['box'])
        if 'label' in item:
            uncertain = []
            for index_glyph,(x,y,r,b) in enumerate(item.pop('_glyphBoxes',()),1):
                actual = [max(0,math.floor(x)),max(0,math.floor(y)),min(WIDTH,math.ceil(r)),min(HEIGHT,math.ceil(b))]
                if actual[0]>=actual[2] or actual[1]>=actual[3] or any(
                        all(lo==hi for lo,hi in image.crop(actual).getextrema())
                        for image in (reference,rendered)):
                    uncertain.append(index_glyph)
            if uncertain:
                item['unverifiedGlyphs'] = uncertain
                item['manualReview'] = 'Check character positions with no verifiable glyph contrast.'
            # 整片单色底也可能被计作有效像素。若文字框缺乏任何可见对比，
            # 不得将“两个纯色块相同”记为文字通过。
            if any(all(lo==hi for lo,hi in frame.crop(item['box']).getextrema())
                   for frame in (reference,rendered)):
                item['manualReview'] = 'Uniform label crop. Text visibility cannot be verified.'
            item['evidence'] = ('failed' if item.get('failure') else
                                'manual' if item.get('manualReview') else 'matched')
        item.update(id=f'R{index:04}',error=error,limit=REPLICATE_LIMIT,
                    passed=error is not None and error <= REPLICATE_LIMIT and
                    item.get('evidence','matched')=='matched')
        if item['kind'] in ('crossing','ambiguous','branch'):
            item['manualReview'] = ('Interior crossing. No connection inferred.' if item['kind']=='crossing'
                                    else 'Check if touching lines form a junction in the source.')
        if item.get('manualReview'):
            manual.append(item['id'])
    return {'reference':Path(ref).name, 'checks':boxes, 'manualReview':manual,
            'passed':all(row['passed'] for row in boxes)}
