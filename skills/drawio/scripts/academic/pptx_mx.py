"""Read all draw.io pages and map flat mxCells to the editable SVG subset."""
import base64
import html
import math
import re
import urllib.parse
import zlib
import warnings

from lxml import etree as ET


def xml(data):
    return ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True))


def pages(root):
    if root.tag == 'mxfile':
        diagrams = root.findall('diagram')
        if not diagrams:
            raise ValueError('Empty mxfile')
        for diagram in diagrams:
            yield mx(diagram)
    elif ET.QName(root).localname == 'svg':
        yield root
    else:
        yield mx(root)


def edge_label(points, geometry):
    """沿折线弧长定位标签。relative=1 时，x 从 -1 到 1 对应起点到终点。"""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    relative = geometry.get('relative') == '1'
    x, y = (float(geometry.get(k, 0)) for k in ('x', 'y'))
    offset = geometry.find('mxPoint[@as="offset"]')
    dx, dy = (float(offset.get(k, 0)) if offset is not None else 0 for k in ('x', 'y'))
    if not relative:
        x, y = 0, 0
    if abs(x) > 1 or not sum(lengths):
        raise ValueError('Invalid edge label position')
    distance = (x+1)*sum(lengths)/2
    for a, b, size in zip(points, points[1:], lengths):
        if size and distance <= size + 1e-8:
            ux, uy = (b[0]-a[0])/size, (b[1]-a[1])/size
            return a[0]+distance*ux+y*uy+dx, a[1]+distance*uy-y*ux+dy
        distance -= size
    raise ValueError('Cannot place edge label')


def label(svg, value, x, y, style, edge_bg=None, *, cell_id=None):
    if not value:
        return
    if re.search(r'<(?:sub|sup|math|img)\b|\\\(|\$\$', value, re.I):
        raise ValueError('Convert draw.io math or images to native SVG runs before export')
    value = html.unescape(re.sub('<[^>]*>', '', re.sub('<br */?>', '\n', value, flags=re.I)))
    size = float(style.get('fontSize', 12))
    face = int(style.get('fontStyle', 0))
    lines = value.splitlines()
    for i, line in enumerate(lines):
        item = ET.SubElement(svg, 'text', {
            'font-family': style.get('fontFamily', 'Arial'), 'font-size': str(size),
            'font-weight': '700' if face & 1 else '400',
            'font-style': 'italic' if face & 2 else 'normal',
            'text-anchor': 'middle', 'fill': style.get('fontColor', '#000000'),
            'x': str(x), 'y': str(y+.35*size+(i-(len(lines)-1)/2)*size*1.15),
        })
        item.text = line
        if cell_id:
            item.set('mx-label-source',cell_id)
        if edge_bg:
            bg = style.get('labelBackgroundColor', 'default')
            item.set('mx-label-background', edge_bg if bg == 'default' else bg)


def mx(root):
    if root.tag == 'mxfile':
        if len(root.findall('diagram')) != 1:
            raise ValueError('Use pages() for multi-page draw.io')
        root = root.find('diagram')
    if root.tag == 'diagram':
        if len(root):
            root = root[0]
        else:
            data = zlib.decompress(base64.b64decode(root.text), -15).decode()
            root = xml(urllib.parse.unquote(data).encode())
    if root.tag != 'mxGraphModel':
        raise ValueError('Expected mxGraphModel')
    svg = ET.Element('svg', viewBox='0 0 '+root.get('pageWidth', '1169')+' '+root.get('pageHeight', '827'))
    cells = root.findall('.//mxCell')
    edges = {cell.get('id') for cell in cells if cell.get('edge') == '1'}
    boxes = {}
    # 边可能排在终点之前，必须先解析全部结点，再按原有绘制顺序输出。
    for cell in cells:
        geometry = cell.find('mxGeometry')
        if geometry is None:
            if cell.get('edge') == '1' or cell.get('vertex') == '1':
                raise ValueError(f'Missing mxGeometry for {cell.get("id")}')
            continue
        if cell.get('parent') in edges:
            raise ValueError('Use the edge value for draw.io edge labels, not child cells')
        x, y, w, h = (float(geometry.get(k, 0)) for k in ('x','y','width','height'))
        if cell.get('parent') in boxes:
            px, py = boxes[cell.get('parent')][:2]
            x, y = x+px, y+py
        boxes[cell.get('id')] = x, y, w, h
    for cell in cells:
        geometry = cell.find('mxGeometry')
        if geometry is None:
            continue
        x, y, w, h = boxes[cell.get('id')]
        style = dict(i.split('=', 1) for i in cell.get('style','').split(';') if '=' in i)
        attrs = {'stroke': style.get('strokeColor', '#000000'), 'stroke-width': style.get('strokeWidth','1'),
                 'fill': style.get('fillColor','#ffffff')}
        if style.get('dashed') == '1':
            attrs['stroke-dasharray'] = style.get('dashPattern', '4 3')
        value = cell.get('value') or cell.getparent().get('label')
        if 'image' in style or style.get('shape','').startswith('mxgraph.'):
            raise ValueError('Expand draw.io images and stencils before export')
        if style.get('rotation', '0') != '0':
            raise ValueError('Flatten rotated draw.io cells before export')
        if value and re.search(r'<(?!br[ /]*>)[^>]+>', value, flags=re.I):
            warnings.warn('Rich HTML labels are converted to plain editable text', stacklevel=2)
        if cell.get('edge') == '1':
            if style.get('curved') == '1':
                raise ValueError('Curved edge requires explicit straight segments')
            def end(k):
                point = geometry.find('mxPoint[@as="'+k+'Point"]')
                if point is not None:
                    return float(point.get('x',0)), float(point.get('y',0))
                if cell.get(k) not in boxes:
                    raise ValueError(f'Unresolved draw.io {k} at {cell.get("id")}')
                left, top, width, height = boxes[cell.get(k)]
                prefix = 'exit' if k == 'source' else 'entry'
                if prefix+'X' not in style or prefix+'Y' not in style:
                    warnings.warn('Implicit connector anchors default to the node center. Check endpoint positions.', stacklevel=2)
                return left+width*float(style.get(prefix+'X',.5)), top+height*float(style.get(prefix+'Y',.5))
            points = [end('source')]
            points.extend((float(p.get('x', 0)), float(p.get('y', 0))) for p in geometry.findall('Array/mxPoint'))
            points.append(end('target'))
            if cell.get('id'):
                attrs['id'] = cell.get('id')
            attrs.update({'fill':'none', 'mx-start':style.get('startArrow','none'), 'mx-end':style.get('endArrow','classic')})
            ET.SubElement(svg, 'polyline', points=' '.join('%s,%s'%p for p in points), **attrs)
            if value:
                bg = root.get('background','#ffffff')
                label(svg, value, *edge_label(points, geometry), style, bg if bg != 'none' else '#ffffff',
                      cell_id=cell.get('id'))
            continue
        shape = style.get('shape', cell.get('style','').split(';')[0])
        if '=' not in shape and shape not in ('','text','group','rect','rectangle','ellipse','rhombus','triangle'):
            raise ValueError(f'Unsupported draw.io shape {shape}, expand it into basic geometry')
        if shape == 'triangle':
            points = {'east':[(0,0),(1,.5),(0,1)], 'west':[(1,0),(0,.5),(1,1)],
                      'south':[(0,0),(.5,1),(1,0)], 'north':[(0,1),(.5,0),(1,1)]}[style.get('direction','east')]
            ET.SubElement(svg, 'polygon', points=' '.join(f'{x+i*w},{y+j*h}' for i,j in points), **attrs)
        elif shape not in ('text','group'):
            radius = float(style.get('arcSize',16))/2 if style.get('rounded') == '1' else 0
            ET.SubElement(svg, 'rect', x=str(x), y=str(y), width=str(w), height=str(h),
                          rx=str(radius), kind=shape, **attrs)
        label(svg, value, x+w/2, y+h/2, style,cell_id=cell.get('id'))
    return svg
