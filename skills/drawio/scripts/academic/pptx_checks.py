"""Run the same active RGB test on the final slide and on each connection end."""
import json
import math
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qa'))
from figure_qa import active_error, REPLICATE_LIMIT

WIDTH, HEIGHT = 1920, 1080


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


def reference_frame(ref, aspect):
    with Image.open(ref) as original:
        src = original.convert('RGBA')
    if aspect and abs(src.width - aspect*src.height) > max(1, src.width*.002):
        raise ValueError(f'Source and reference aspect mismatch on {ref}')
    sc = .965*min(WIDTH/src.width,HEIGHT/src.height)
    size = tuple(round(d*sc) for d in src.size)
    frame = Image.new('RGB',(WIDTH,HEIGHT),'white')
    image = src.resize(size,Image.Resampling.LANCZOS)
    frame.paste(image, ((WIDTH-size[0])//2,(HEIGHT-size[1])//2), image)
    return frame


def inspect_frame(reference, rendered, ref, entries, emu, *, wires=()):
    boxes = [{'kind':'page','box':[0,0,WIDTH,HEIGHT]}, *connection_sites(wires,emu)]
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
        item.update(id=f'R{index:04}',error=error,limit=REPLICATE_LIMIT,
                    passed=error is not None and error <= REPLICATE_LIMIT)
        if item['kind'] in ('crossing','ambiguous','branch'):
            item['manualReview'] = ('Interior crossing. No connection inferred.' if item['kind']=='crossing'
                                    else 'Check if touching lines form a junction in the source.')
            manual.append(item['id'])
    return {'reference':Path(ref).name, 'checks':boxes, 'manualReview':manual,
            'passed':all(row['passed'] for row in boxes)}
