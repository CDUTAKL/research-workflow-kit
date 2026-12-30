"""Export supported SVG or draw.io pages as native, editable PowerPoint objects."""
import math
from hashlib import sha256
import re
import sys
import warnings
from pathlib import Path

from lxml import etree as ET
from PIL import ImageColor
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from pptx_mx import mx, pages, xml
from pptx_mixed import office_faces, explicit_cjk
from pptx_checks import WIDTH, require_unique_ids, slide_bounds
from pptx_curve import native_curve, segments as curve_segments
from pptx_svg import INHERIT, length, marker_geometry, paths, style, text_runs, transform

ARROWS = {'block':'triangle', 'blockThin':'triangle', 'classic':'stealth', 'classicThin':'stealth',
          'open':'arrow', 'openThin':'arrow', 'diamond':'diamond', 'diamondThin':'diamond', 'oval':'oval'}


def color(value):
    return RGBColor(*ImageColor.getrgb(value)[:3])


def write_run(paragraph, text, attrs, size, offset, unit, script_scale):
    face,east = office_faces(attrs.get('font-family','Arial'))
    run = paragraph.add_run()
    run.text = text
    font = run.font
    font.name = face
    # LibreOffice 对非零 baseline 另做字形缩放。只在指定目标渲染器时反补；
    # 基线按补偿后的字号重新换算，避免把上下标的位移也同步放大。
    effective = size/script_scale if offset else size
    font.size = Pt(max(1, unit(effective)/12700))
    font.bold = attrs.get('font-weight') in ('700','600','800','900','bold')
    font.italic = attrs.get('font-style') in ('italic','oblique')
    font.color.rgb = color(attrs.get('fill','black'))
    properties = run._r.get_or_add_rPr()
    properties.set('lang', 'zh-CN' if re.search('[一-龥]',text) else 'en-US')
    for tag, name in [('ea',east),('cs',face)]:
        node = OxmlElement('a:'+tag)
        node.set('typeface',name)
        properties.append(node)
    if offset:
        properties.set('baseline', str(round(100000*offset/effective)))


def write_text(shapes, element, attrs, x, y, angle, X, Y, unit, script_scale, *, diagnostics=None, labels=None):
    runs = list(text_runs(element, attrs))
    value = ''.join(run[0] for run in runs)
    if not value:
        return
    obj = attrs.get('id') or attrs.get('mx-label-source') or element.getroottree().getpath(element)
    # 只检查真正产生可见文字的片段。组、父文字和 tspan 上继承到的字族、字号
    # 同样有效。工作稿仍可打开编辑，但不可把本地默认 Arial/16 当作原图依据。
    missing = sorted({key for text,own,_,_ in runs if text.strip()
                      for key in ('font-family','font-size') if not own.get(key,'').strip()})
    if missing:
        detail = dict(object=obj,missing=missing,anchor=[x,y],reason='Unspecified SVG typography')
        if diagnostics is not None:
            diagnostics.append(detail)
        warnings.warn(f'Unspecified {", ".join(missing)} on {obj} at ({x:g}, {y:g}). '
                      'Declare the font explicitly or inherit it before automatic acceptance.', stacklevel=2)
    size = length(attrs.get('font-size', 16), 16)
    anchor = attrs.get('text-anchor','start')
    width = max(1.1, sum(1.03 if ord(ch)>255 else .66 for ch in value)+.4)*size
    height = size*1.4
    radians = math.radians(angle)
    ox = {'middle':0, 'start':.5, 'end':-.5}[anchor]*width
    oy = -size*(.37 if re.search('[一-龥]',value) else .345)
    left = x+ox*math.cos(radians)-oy*math.sin(radians)-width/2
    top = y+ox*math.sin(radians)+oy*math.cos(radians)-height/2
    shape = shapes.add_textbox(X(left), Y(top), unit(width), unit(height))
    if attrs.get('mx-label-background', 'none') != 'none':
        shape.fill.solid()
        shape.fill.fore_color.rgb = color(attrs['mx-label-background'])
    shape.rotation = angle
    shape.name = value
    frame = shape.text_frame
    frame.auto_size = None
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    paragraph = frame.paragraphs[0]
    paragraph.alignment = {'middle':PP_ALIGN.CENTER,'start':PP_ALIGN.LEFT,'end':PP_ALIGN.RIGHT}[anchor]
    for text, own, z, offset in runs:
        write_run(paragraph, text, own, z, offset, unit, script_scale)
    if labels is not None and value.strip():
        # 检测基准来自源 SVG，记录一次后保持不动。不能随着候选文字移动校验框，
        # 也不能把为 LibreOffice 反补过的字号当作源字号。
        labels.append(dict(id=f'T{len(labels)+1:03}',object=obj,shape=shape.shape_id,angle=angle,
                           anchor=[X(x),Y(y)],align=anchor,text=value,
                           runs=[dict(text=text,size=unit(z),sourceSize=z,shift=unit(offset),
                                      family=own.get('font-family','').split(',')[0].strip(" '\""),
                                      cjkFamily=explicit_cjk(own.get('font-family','')),
                                      bold=own.get('font-weight') in ('700','600','800','900','bold'),
                                      italic=own.get('font-style') in ('italic','oblique'))
                                 for text,own,z,offset in runs]))


def add_page(prs, root, libreoffice, *, name_paths=False):
    x0,y0,w,h = map(float,root.get('viewBox','').replace(',',' ').split())
    if w<=0 or h<=0 or not all(map(math.isfinite, (x0,y0,w,h))):
        raise ValueError('Invalid SVG viewBox')
    scale = min(prs.slide_width/w, prs.slide_height/h)*.965
    script_scale = .58 if libreoffice else 1
    # 参考图使用整数像素居中。奇数宽度时半像素会让细线端点出现虚假的色差。
    # 以相同的取整规则映射原点和两端，字号与线宽仍用原比例。
    scale_x = scale_y = scale
    left = (prs.slide_width-w*scale)/2
    top = (prs.slide_height-h*scale)/2
    if libreoffice:
        emu = prs.slide_width/WIDTH
        px,py,pw,ph = slide_bounds(w/h)
        left,top = px*emu,py*emu
        scale_x,scale_y = pw*emu/w,ph*emu/h
    def unit(n):
        return round(length(n)*scale)
    def X(x):
        return round(left+(float(x)-x0)*scale_x)
    def Y(y):
        return round(top+(float(y)-y0)*scale_y)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shapes = slide.shapes
    shapes.turbo_add_enabled = True
    definitions = {e.get('id'):e for e in root.iter() if e.get('id')}
    if root.find('.//{*}style') is not None:
        raise ValueError('Inline SVG styles before export')
    endpoints = []
    wires = []
    curves = []
    font_warnings = []
    labels = []
    serial = 0

    def paint(shape, attrs, line=False):
        fill = attrs.get('fill','black')
        stroke = attrs.get('stroke','none')
        if not line:
            if fill.startswith('url(#'):
                warnings.warn('Gradient is approximated by a two-color PowerPoint fill', stacklevel=2)
                stops = list(definitions[fill[5:-1]])
                shape.fill.gradient()
                shape.fill.gradient_angle = 275
                for stop, source in zip(shape.fill.gradient_stops, [stops[0],stops[-1]]):
                    stop.color.rgb = color(source.get('stop-color'))
            elif fill == 'none':
                shape.fill.background()
            else:
                shape.fill.solid()
                shape.fill.fore_color.rgb = color(fill)
        if stroke == 'none':
            shape.line.fill.background()
        else:
            shape.line.color.rgb = color(stroke)
            shape.line.width = max(1, unit(attrs.get('stroke-width',1)))
            if attrs.get('stroke-dasharray','none') != 'none':
                shape.line.dash_style = 4

    def freeform(points, attrs, close=True):
        builder = shapes.build_freeform(*points[0])
        builder.add_line_segments(points[1:], close=close)
        shape = builder.convert_to_shape()
        # python-pptx 的自由图形直接写入形状树，不推进快速添加的缓存。
        # 刷新最大编号，避免下一个文本框或连线与箭头同号，被校准器误改。
        shapes.turbo_add_enabled = True
        paint(shape, attrs)
        return shape

    def connector(part, attrs):
        # 端点从源坐标独立记录。即使后续导出漏画箭头，渲染验收仍能定位它。
        points = [(X(x), Y(y)) for x,y in part]
        segments = [(a,b) for a,b in zip(points, points[1:]) if a != b]
        if not segments:
            raise ValueError('Degenerate connector has no direction')
        nonlocal serial
        serial += 1
        wire_id = f'L{serial:03}'
        if attrs.get('stroke','none') != 'none':
            wires.append({'id':wire_id, 'object':attrs.get('id',wire_id), 'segments':segments,
                          'marked': [key for key in ('start','end') if any(
                              attrs.get(prefix+key,'none')!='none' for prefix in ('marker-','mx-'))]})
        edges = []
        for start, end in segments:
            edge = shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*start,*end)
            paint(edge, attrs, line=True)
            # 为可回读稿保留一条折线内部的分段关系。名称不保存坐标、颜色或原图。
            if name_paths and len(segments)>1:
                edge.name = f'Wire {wire_id} segment {len(edges)+1}'
            edges.append(edge)
        # 两条原生 PPT 线段用平头相接时，直角外侧会缺四分之一块。对 SVG
        # 默认直角斜接，用同色的可编辑小方形补齐，保留原来的节点和连线端点。
        if (attrs.get('stroke','none') != 'none' and attrs.get('stroke-dasharray','none') == 'none'
                and attrs.get('stroke-linejoin','miter') == 'miter'):
            width = max(1,unit(attrs.get('stroke-width',1)))
            for (a,b),(_,c) in zip(segments,segments[1:]):
                if (a[0]==b[0] and b[1]==c[1]) or (a[1]==b[1] and b[0]==c[0]):
                    joint = shapes.add_shape(MSO_SHAPE.RECTANGLE,b[0]-width//2,b[1]-width//2,width,width)
                    joint.name = wire_id+'-miter'
                    paint(joint,{'fill':attrs['stroke']})
        for first, key, tag in ((True, 'start', 'headEnd'), (False, 'end', 'tailEnd')):
            index = 0 if first else -1
            start, end = segments[index]
            dx, dy = end[0]-start[0], end[1]-start[1]
            tip = start if first else end
            marker = attrs.get('marker-'+key,'none')
            arrow = attrs.get('mx-'+key,'none')
            if marker != 'none' or arrow != 'none' or attrs.get('stroke','none') != 'none':
                endpoints.append({'side':key, 'point':tip, 'toward':end if first else start,
                                  'line':wire_id, 'object':attrs.get('id',wire_id)})
            if arrow != 'none':
                if arrow not in ARROWS:
                    raise ValueError(f'Unsupported draw.io {key} arrow {arrow}')
                node = OxmlElement('a:'+tag)
                node.set('type', ARROWS[arrow])
                edges[index].line._get_or_add_ln().append(node)
            if marker != 'none':
                for contour, paint_style, close in marker_geometry(
                        marker, definitions, attrs, first, part[index], (dx,dy)):
                    shape = freeform([(X(x),Y(y)) for x,y in contour],paint_style,close)
                    shape.name = 'marker-'+key

    def curve(attrs,dx,dy):
        raw = curve_segments(attrs)
        parts = [tuple((X(x+dx),Y(y+dy)) for x,y in part) for part in raw]
        if any(len(set(part))<2 for part in parts) or length(attrs.get('stroke-width',1))<=0:
            raise ValueError('Bézier stroke or segment is too small')
        shape = native_curve(shapes,parts)
        shapes.turbo_add_enabled = True  # 贝塞尔曲线也通过自由图形创建。
        paint(shape,attrs)
        key = f'C{len(curves)+1:03}'
        shape.name = attrs.get('id',key)
        curves.append({'id':key,'object':shape.name,'parts':parts})
        for side,part in (('start',parts[0]),('end',parts[-1][::-1])):
            target = next(p for p in part if p != part[0])
            endpoints.append(dict(line=key,object=shape.name,side=side,point=part[0],toward=target))

    def draw(element, inherited, dx=0, dy=0, seen=()):
        if not isinstance(element.tag,str):
            return
        kind = ET.QName(element).localname
        if kind in ('defs','metadata','title','desc','clipPath','marker'):
            return
        attrs = style(element, inherited)
        if attrs.get('display') == 'none' or attrs.get('visibility') == 'hidden':
            return
        tx, ty, (angle, cx, cy) = transform(attrs.get('transform',''),kind=='text')
        dx, dy = dx+tx, dy+ty
        child_props = {key:value for key,value in attrs.items() if key in INHERIT}
        if kind in ('svg','g'):
            if kind == 'svg' and element is not root:
                raise ValueError('Flatten nested SVG viewports')
            for child in element:
                draw(child, child_props, dx, dy, seen)
            return
        x, y = length(attrs.get('x',0)), length(attrs.get('y',0))
        if angle:
            a = math.radians(angle)
            x,y = cx+(x-cx)*math.cos(a)-(y-cy)*math.sin(a), cy+(x-cx)*math.sin(a)+(y-cy)*math.cos(a)
        x, y = x+dx, y+dy
        if kind == 'use':
            href = element.get('href') or element.get('{http://www.w3.org/1999/xlink}href','')
            if not href.startswith('#') or href[1:] not in definitions or href in seen:
                raise ValueError(f'Unresolved or circular SVG use {href}')
            draw(definitions[href[1:]],child_props,x,y,seen+(href,))
            return
        if kind == 'text':
            write_text(shapes,element,attrs,x,y,angle,X,Y,unit,script_scale,
                       diagnostics=font_warnings,labels=labels)
            return
        if kind in ('rect','circle','ellipse'):
            if kind != 'rect':
                rx,ry = (length(attrs.get('r',attrs.get(k))) for k in ('rx','ry'))
                x, y = length(attrs.get('cx',0))+dx-rx, length(attrs.get('cy',0))+dy-ry
                width, height = 2*rx, 2*ry
                preset = MSO_SHAPE.OVAL
            else:
                width,height = length(attrs['width'],w),length(attrs['height'],h)
                radius = length(attrs.get('rx',0))
                preset = {'ellipse':MSO_SHAPE.OVAL,'rhombus':MSO_SHAPE.DIAMOND}.get(
                    attrs.get('kind'),MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
            shape = shapes.add_shape(preset,X(x),Y(y),X(x+width)-X(x),Y(y+height)-Y(y))
            if preset == MSO_SHAPE.ROUNDED_RECTANGLE:
                shape.adjustments[0] = min(.5,radius/min(width,height))
            paint(shape,attrs)
            return
        if kind=='path' and re.search('[AaCcQqSsTt]',attrs.get('d','')):
            try:
                curve(attrs,dx,dy)
            except (ValueError,IndexError,AssertionError) as exc:
                obj = attrs.get('id') or element.getroottree().getpath(element)
                raise ValueError(f'SVG path {obj}: {exc}') from exc
            return
        contours = paths(kind,attrs)
        if not contours and any(attrs.get('marker-'+pos,'none')!='none' for pos in ('start','end')):
            raise ValueError('Empty line with SVG marker')
        for index, part in enumerate(contours):
            part = [(x+dx,y+dy) for x,y in part]
            if len(part)<2:
                raise ValueError('Expected two or more points')
            if attrs.get('fill','black')=='none' or len(part)==2:
                # 同一 SVG path 可以含多次 M。首尾标记只属于整条路径的首尾，
                # 中间子路径的端点仍保留在检查清单内，以发现意外复制的箭头。
                props = attrs.copy()
                if index > 0:
                    props.pop('marker-start', None)
                if index < len(contours)-1:
                    props.pop('marker-end', None)
                connector(part,props)
            elif any(attrs.get('marker-'+pos,'none')!='none' for pos in ('start','end')):
                raise ValueError('Use fill="none" on paths with markers or expand the marker')
            else:
                pts = [(X(x),Y(y)) for x,y in part]
                xx,yy = zip(*pts)
                if len(pts) in (4,5) and len(set(pts)) == 4 and len(set(xx)) == len(set(yy)) == 2:
                    paint(shapes.add_shape(MSO_SHAPE.RECTANGLE,min(xx),min(yy),max(xx)-min(xx),max(yy)-min(yy)),attrs)
                else:
                    freeform(pts,attrs)

    draw(root,{})
    require_unique_ids(slide,len(prs.slides))
    for obj in shapes:
        obj.shadow.inherit = False
        for ref in obj._element.xpath('./p:style/a:effectRef'):
            ref.set('idx','0')
    return {'canvas':[w,h], 'endpoints':endpoints, 'wires':wires, 'aspect':w/h, 'objects':len(shapes),
            'fontWarnings':font_warnings, 'curves':curves, 'labels':labels}


def export(files, out, *, libreoffice=False, name_paths=False):
    prs = Presentation()
    prs.slide_width = 12192000
    prs.slide_height = 6858000
    manifest = []
    for file in files:
        source = Path(file)
        data = source.read_bytes()
        diagrams = list(pages(xml(data)))
        stamp = sha256(data).hexdigest()
        for number, root in enumerate(diagrams, 1):
            try:
                record = add_page(prs,root,libreoffice,name_paths=name_paths)
            except ValueError as exc:
                raise ValueError(f'{source.name} page {number}: {exc}') from exc
            suffix = f'.p{number}.png' if len(diagrams)>1 else '.png'
            record.update(source=source.name, sourceSha256=stamp, page=number, reference=source.with_suffix(suffix))
            manifest.append(record)
            print(file,number,record['objects'],flush=True)
    if not manifest:
        raise ValueError('Provide at least one diagram')
    # 关闭对象阴影后仍需清除主题阴影，否则在另一台电脑重开时可能恢复。
    for part in prs.part.package.iter_parts():
        if 'theme' in str(part.partname):
            tree = xml(part.blob)
            for tag in ('outerShdw','innerShdw','prstShdw'):
                for node in tree.findall('.//{*}'+tag):
                    node.getparent().remove(node)
            part._blob = ET.tostring(tree,encoding='UTF-8',xml_declaration=True)
    prs.save(out)
    return manifest


if __name__ == '__main__':
    export(sys.argv[2:],sys.argv[1])
