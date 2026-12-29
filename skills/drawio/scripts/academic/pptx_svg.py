"""Strict SVG subset for native PowerPoint runs, straight lines and markers."""
import math
import re

from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from lxml import etree as ET


INHERIT = {
    'stroke', 'stroke-width', 'fill', 'stroke-dasharray', 'stroke-linejoin', 'text-anchor',
    'font-size', 'font-family', 'font-weight', 'font-style', 'marker-start',
    'marker-mid', 'marker-end', 'stroke-linecap',
}


def style(element, inherited):
    local = dict(element.attrib)
    for item in element.get('style', '').split(';'):
        if ':' in item:
            key, value = item.split(':', 1)
            local[key.strip()] = value.strip()
    for key in ('opacity','stroke-opacity','fill-opacity'):
        if key in local and length(local[key],1) != 1:
            raise ValueError(f'Expand SVG {key} before export')
    for key in ('clip-path', 'mask', 'filter', 'marker', 'marker-mid'):
        if local.get(key, 'none') != 'none':
            raise ValueError(f'Unsupported SVG {key}, expand it before export')
    for key in ('font-family','font-size'):
        if local.get(key) == 'inherit':
            local.pop(key)
    return {**inherited, **local}


def length(value, basis=None):
    value = str(value).strip()
    if value.endswith('%') and basis is not None:
        n = float(value[:-1]) * basis / 100
    elif value.endswith('em') and basis is not None:
        n = float(value[:-2]) * basis
    else:
        n = float(value.removesuffix('px'))
    if not math.isfinite(n):
        raise ValueError('Non-finite SVG length')
    return n


def transform(value, text=False):
    """嵌套平移可相加。遇到不支持的矩阵要停止，避免只移动标签而遗漏图形。"""
    x = y = 0
    rotate = None
    rest = value.strip()
    while rest:
        command = re.match(r'(\w+)\s*\(([^()]*)\)', rest)
        if not command:
            raise ValueError(f'Invalid SVG transform: {value}')
        name = command[1]
        args = [length(v) for v in re.split(r'[,\s]+', command[2].strip())]
        if name == 'translate' and len(args) in (1, 2) and rotate is None:
            x += args[0]
            y += args[1] if len(args) == 2 else 0
        elif name == 'rotate' and text and len(args) in (1, 3) and rotate is None:
            rotate = args if len(args) == 3 else [args[0], 0, 0]
        else:
            raise ValueError(f'Unsupported SVG transform: {value}, flatten it first')
        rest = rest[command.end():].strip().lstrip(',').strip()
    return x, y, rotate or (0, 0, 0)


def text_runs(element, base):
    """按原始顺序处理正文、局部样式与尾文，禁止把无偏移的 tspan 当作下标。"""
    def walk(node, attrs, size, offset):
        if node.text:
            yield node.text, attrs, size, offset
        for span in node:
            if isinstance(span.tag, str):
                if ET.QName(span).localname != 'tspan':
                    raise ValueError('Expected simple text/tspan runs')
                own = style(span, {})
                if any(k in own for k in ('x', 'y', 'dx', 'dy', 'rotate', 'transform')):
                    raise ValueError('Positioned SVG tspan requires separate text objects')
                child_size = length(own.get('font-size', size), size)
                shift = own.get('baseline-shift', 'baseline')
                # SVG 的百分比偏移相对字号，PPT 的 baseline 单位是字号的千分之一百分比。
                if shift in ('super', 'sub', 'baseline'):
                    delta = {'super': .4, 'sub': -.2, 'baseline': 0}[shift] * child_size
                else:
                    delta = length(shift, child_size)
                yield from walk(span, {**attrs, **own}, child_size, offset + delta)
            if span.tail:
                yield span.tail, attrs, size, offset
    yield from walk(element, base, length(base.get('font-size', 16), 16), 0)


def paths(kind, attrs):
    """只接受直线组成的轮廓。曲线、奇数个坐标都必须在转换前显式处理。"""
    if kind == 'path':
        pen = RecordingPen()
        parse_path(attrs['d'], pen)
        parts = []
        for op, points in pen.value:
            if op == 'moveTo':
                parts.append([])
            if op in ('moveTo', 'lineTo'):
                parts[-1].append(points[0])
            elif op not in ('closePath', 'endPath'):
                raise ValueError('Curved path requires flattening')
        return parts
    if kind in ('polygon', 'polyline'):
        values = [length(v) for v in re.split(r'[,\s]+', attrs['points'].strip())]
        if len(values) % 2:
            raise ValueError('Unpaired SVG point')
        points = list(zip(values[::2], values[1::2]))
        if kind == 'polygon' and points and points[-1] != points[0]:
            points.append(points[0])
        return [points]
    if kind == 'line':
        return [[(length(attrs.get('x'+j, 0)), length(attrs.get('y'+j, 0))) for j in '12']]
    raise ValueError(f'Unsupported SVG element {kind}')


def marker_geometry(source, definitions, line, start, endpoint, direction):
    """根据参考点、单位及方向绘制可编辑箭头，避免 Office 的固定箭头缩放。"""
    ref = re.fullmatch(r'''url\(\s*['"]?#([^'"\s)]+)['"]?\s*\)''', source)
    node = definitions.get(ref[1]) if ref else None
    if node is None or ET.QName(node).localname != 'marker':
        raise ValueError(f'Expected local SVG marker, got {source}')
    marker = style(node, {})
    units = marker.get('markerUnits', 'strokeWidth')
    if units not in ('strokeWidth', 'userSpaceOnUse'):
        raise ValueError(f'Unsupported markerUnits {units}')
    unit = length(line.get('stroke-width', 1)) if units == 'strokeWidth' else 1
    width, height = (length(marker.get(k, 3)) for k in ('markerWidth', 'markerHeight'))
    sx = sy = unit
    if min(width, height, unit) <= 0:
        raise ValueError('Marker dimensions and scale must be positive')
    if 'viewBox' in marker:
        _, _, w, h = map(float, marker['viewBox'].replace(',', ' ').split())
        if min(w, h) <= 0:
            raise ValueError('Invalid marker viewBox')
        sx *= width / w
        sy *= height / h
        ratio = marker.get('preserveAspectRatio', 'xMidYMid')
        if ratio == 'none':
            pass
        elif re.fullmatch(r'x(Min|Mid|Max)Y(Min|Mid|Max)( meet)?', ratio):
            sx = sy = min(sx, sy)
        else:
            raise ValueError(f'Unsupported marker preserveAspectRatio: {ratio}')
    rx, ry = (length(marker.get(k, 0)) for k in ('refX', 'refY'))
    orient = marker.get('orient', '0')
    if orient in ('auto', 'auto-start-reverse'):
        angle = math.atan2(direction[1], direction[0])
        if start and orient == 'auto-start-reverse':
            angle += math.pi
    else:
        angle = math.radians(length(orient.removesuffix('deg')))
    cosine, sine = math.cos(angle), math.sin(angle)
    def rotate(x, y):
        x, y = (x-rx)*sx, (y-ry)*sy
        return (endpoint[0]+cosine*x-sine*y, endpoint[1]+sine*x+cosine*y)
    children = [c for c in node if isinstance(c.tag, str)]
    if not children or 'transform' in marker:
        raise ValueError('Expected nonempty marker without a transform')
    for child in children:
        attrs = style(child, {k: v for k, v in marker.items() if k in INHERIT})
        if 'transform' in attrs or any(attrs.get(k, 'none') != 'none' for k in ('marker-start','marker-end')):
            raise ValueError('Expand transformed or nested SVG markers')
        for key in ('stroke', 'fill'):
            if attrs.get(key) in ('context-stroke', 'context-fill'):
                prop = attrs[key].removeprefix('context-')
                attrs[key] = line.get(prop, 'none' if prop == 'stroke' else 'black')
        if attrs.get('stroke', 'none') != 'none':
            if sx != sy:
                raise ValueError('Nonuniform marker stroke requires expansion')
            attrs['stroke-width'] = length(attrs.get('stroke-width', 1))*sx
        if attrs.get('stroke', 'none') == attrs.get('fill', 'black') == 'none':
            raise ValueError('Invisible marker')
        contours = paths(ET.QName(child).localname, attrs)
        if not contours:
            raise ValueError('Empty SVG marker path')
        for part in contours:
            closed = attrs.get('fill', 'black') != 'none'
            if len(set(part)) < (3 if closed else 2):
                raise ValueError('Invalid marker contour')
            yield [rotate(*p) for p in part], attrs, closed
