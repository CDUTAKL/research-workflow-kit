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


def inspect_frame(reference, rendered, ref, entries, emu):
    boxes = [('page',[0,0,WIDTH,HEIGHT]), *endpoint_boxes(entries, emu)]
    # 可附加文字、分叉点等局部框；额外框不得替换自动检测或改变通过阈值。
    sidecar = Path(ref).with_suffix('.regions.json')
    if sidecar.is_file():
        data = json.loads(sidecar.read_text(encoding='utf8'))
        if not isinstance(data,list) or not data:
            raise ValueError(f'Expected a nonempty list of region boxes in {sidecar}')
        for box in data:
            if not isinstance(box,list) or len(box)!=4 or any(type(i) != int for i in box):
                raise ValueError(f'Invalid region {box}')
            boxes.append(('manual',box))
    results = []
    for kind, box in boxes:
        error = active_error(reference, rendered, box)
        results.append({'kind':kind, 'box':box, 'error':error, 'limit':REPLICATE_LIMIT,
                        'passed':error is not None and error <= REPLICATE_LIMIT})
    return {'reference':Path(ref).name, 'checks':results, 'passed':all(row['passed'] for row in results)}
