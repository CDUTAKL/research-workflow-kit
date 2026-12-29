"""Editable open SVG Béziers. Geometry stays cubic, never a sampled polyline."""
import math
import re

from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from pptx.oxml.xmlchemy import OxmlElement


def segments(attrs):
    """返回每段的起点、控制点和终点。二次曲线精确升阶，端点及切线不变。"""
    data = attrs['d']
    if re.search('[aA]',data):
        raise ValueError('Elliptical arc A/a would require approximation. Convert it explicitly first')
    if re.search('[zZ]',data) or attrs.get('fill','black') != 'none':
        raise ValueError('Only open Béziers with fill="none" are supported')
    if any(attrs.get(key,'none') != 'none' for key in ('marker-start','marker-end')):
        raise ValueError('Expand Bézier endpoint markers into editable paths first')
    if (attrs.get('stroke','none') == 'none' or attrs.get('stroke-dasharray','none') != 'none'
            or attrs.get('stroke-linecap','butt') != 'butt' or attrs.get('stroke-linejoin','miter') != 'miter'):
        raise ValueError('Expected a visible solid Bézier stroke with butt caps and miter joins')
    pen = RecordingPen()
    parse_path(data,pen)
    result = []
    start = None
    for op,points in pen.value:
        if op == 'moveTo':
            if start is not None:
                raise ValueError('Split disconnected Bézier subpaths into separate paths')
            start = points[0]
            continue
        if op == 'endPath':
            continue
        if op == 'qCurveTo' and len(points)==2:
            control,end = points
            def elevate(anchor):
                return tuple((v+2*c)/3 for v,c in zip(anchor,control))
            points = (elevate(start),elevate(end),end)
        elif not ((op=='curveTo' and len(points)==3) or (op=='lineTo' and len(points)==1)):
            raise ValueError(f'Unsupported Bézier command {op}')
        part = (start,*points)
        if len(set(part))<2 or any(not math.isfinite(v) for pair in part for v in pair):
            raise ValueError('Degenerate or nonfinite Bézier segment')
        result.append(part)
        start = points[-1]
    if not result:
        raise ValueError('Empty Bézier path')
    return result


def native_curve(shapes, parts):
    # python-pptx 提供自由曲线外壳，线段构造器不接受控制点。直接写入原生
    # cubicBezTo，控制点用包围盒内的相对 EMU，绝不能把控制多边形当成路径。
    xx,yy = zip(*(p for part in parts for p in part))
    left,top = min(xx),min(yy)
    right,bottom = max(xx),max(yy)
    if right==left or bottom==top:
        raise ValueError('Zero-area Bézier. Use straight SVG segments for a collinear axis')
    builder = shapes.build_freeform(left,top)
    builder.add_line_segments([(right,bottom)],close=False)
    shape = builder.convert_to_shape()
    path, = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    del path[:]
    path.set('fill','none')
    def append(tag,points):
        cmd = OxmlElement('a:'+tag)
        for x,y in points:
            pt = OxmlElement('a:pt')
            pt.set('x',str(x-left))
            pt.set('y',str(y-top))
            cmd.append(pt)
        path.append(cmd)
    append('moveTo',parts[0][:1])
    for part in parts:
        append('cubicBezTo' if len(part)==4 else 'lnTo',part[1:])
    return shape


def curve_sites(curves,emu,width,height):
    """仅用于验收的局部采样。导出形状仍由解析控制点定义，不把采样点当作分叉。"""
    for item in curves:
        seen = set()
        for n,part in enumerate(item['parts'],1):
            # 利用贝塞尔导数的上界选取步数，相邻样本间距不超过 36 像素。
            points = [(x/emu,y/emu) for x,y in part]
            span = max(math.dist(p,q) for p,q in zip(points,points[1:]))
            count = max(2,math.ceil((len(points)-1)*span/36))
            if count>8192:
                raise ValueError(f'Curve control range too large on {item["object"]}')
            for j in range(1 if n==1 else 0,count):
                t = j/count
                level = points
                while len(level)>1:
                    level = [tuple(a*(1-t)+b*t for a,b in zip(p,q)) for p,q in zip(level,level[1:])]
                x,y = map(round,level[0])
                if not 0<=x<width or not 0<=y<height:
                    raise ValueError(f'Curve outside slide on {item["object"]}')
                if (x,y) in seen:
                    continue
                seen.add((x,y))
                row = dict(kind='curve',line=item['id'],object=item['object'],point=[x,y],segment=n,
                           box=[max(0,x-23),max(0,y-23),min(width,x+23),min(height,y+23)])
                if len(seen)==1:
                    row['manualReview'] = 'Check all curve intersections and connections against source semantics.'
                yield row
