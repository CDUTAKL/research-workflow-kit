"""Read back native academic PPTX objects into a separate vector print export.

For the supported subset of editable_pptx decks only. Rendering takes the actual
presentation and canvas dimensions. It never reads the source SVG or reference
pixels and cannot certify the appearance of a desktop export.
"""
from pptx_evidence import digest
import argparse
from collections import deque
from itertools import groupby
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from lxml import etree as ET
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.oxml.shapes.autoshape import CT_Shape
from pptx.shapes.autoshape import Shape

from pptx_labels import CJK
from pptx_checks import WIDTH, HEIGHT, require_unique_ids, slide_bounds

SVG = 'http://www.w3.org/2000/svg'
FACES = {'苹方-简':'PingFang SC','黑体-简':'Heiti SC','宋体-简':'Songti SC'}


def num(v):
    return f'{v:.5f}'.rstrip('0').rstrip('.') or '0'


def emit(root,tag,**props):
    return ET.SubElement(root,tag,{k.replace('_','-'):num(v) if isinstance(v,(float,int)) else str(v)
                                  for k,v in props.items()})


def one(node,expr):
    found = node.xpath(expr)
    if len(found)!=1:
        raise ValueError(f'Expected exactly one {expr}')
    return found[0]


def solid(node):
    if node.xpath('./a:noFill'):
        return 'none'
    c = one(node,'./a:solidFill/a:srgbClr')
    val = c.get('val','')
    if len(c) or not re.fullmatch('[0-9a-fA-F]{6}',val):
        raise ValueError('Expected opaque RGB colour')
    return '#'+val


def original_miter(q,x,y,width,stroke):
    """按写入器的整数 EMU 规则重建补片。整棵 XML 相同才允许省略重复绘制。"""
    shape = Shape(CT_Shape.new_autoshape_sp(q.shape_id,q.name,'rect',
                  x-width//2,y-width//2,width,width),None)
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(stroke[1:])
    shape.line.fill.background()
    shape.shadow.inherit = False
    one(shape._element,'./p:style/a:effectRef').set('idx','0')
    return ET.tostring(q._element,method='c14n',exclusive=True)==ET.tostring(
        shape._element,method='c14n',exclusive=True)


def check_layers(slide):
    """先查原始 XML。幻灯片对象迭代器不会列出背景、母版图元和兼容分支。"""
    page = slide._element
    layout = slide.slide_layout
    master = layout.slide_master
    if page.get('show','1') not in ('1','true'):
        raise ValueError('Hidden slide requires a desktop export')
    for layer in (page,layout._element,master._element):
        if layer.xpath('./p:cSld/p:bg') and layer is not master._element:
            raise ValueError('Custom slide or layout background requires a desktop export')
        if layer.xpath('./p:clrMapOvr/a:overrideClrMapping[@bg1!="lt1"]'):
            raise ValueError('Unsupported background colour mapping')
        tree = one(layer,'./p:cSld/p:spTree')
        for node in tree:
            if not isinstance(node.tag,str) or node.tag in (
                    qn('p:nvGrpSpPr'),qn('p:grpSpPr'),qn('p:extLst')):
                continue
            if layer is page:
                if node.tag not in (qn('p:sp'),qn('p:cxnSp')):
                    raise ValueError('Unsupported slide layer, picture, chart or group')
            elif node.tag!=qn('p:sp') or not node.xpath('./p:nvSpPr/p:nvPr/p:ph'):
                raise ValueError('Layout or master artwork requires a desktop export')
        if layer is page:
            # 部分编辑器会显式写入单位变换。只允许原点和坐标范围都未改变的根组。
            for xf in tree.xpath('./p:grpSpPr/a:xfrm'):
                if (int(xf.get('rot','0')) or any(xf.get(k,'0') not in ('false','0') for k in ('flipH','flipV'))
                        or one(xf,'./a:off').attrib!=one(xf,'./a:chOff').attrib
                        or one(xf,'./a:ext').attrib!=one(xf,'./a:chExt').attrib):
                    raise ValueError('Unsupported root group transform')
    # 默认空白母版通过主题的第一个背景填充引用白色。仅检查实际引用的样式，
    # 不能因为背景名称仍然叫 bg1 就忽略用户替换后的色值、图片或渐变。
    if master._element.xpath('./p:cSld/p:bg'):
        bg = one(master._element,'./p:cSld/p:bg/p:bgRef[@idx="1001"]/a:schemeClr[@val="bg1"]')
        if len(bg) or not master._element.xpath('./p:clrMap[@bg1="lt1"]'):
            raise ValueError('Unsupported master background')
        theme = master.part.part_related_by(RT.THEME)
        root = ET.fromstring(theme.blob,ET.XMLParser(resolve_entities=False,no_network=True))
        white = root.find('./{*}themeElements/{*}clrScheme/{*}lt1/*')
        fill = root.find('./{*}themeElements/{*}fmtScheme/{*}bgFillStyleLst/*')
        if (white is None or len(white) or not (
                (white.tag==qn('a:srgbClr') and white.get('val','').upper()=='FFFFFF') or
                (white.tag==qn('a:sysClr') and white.get('val')=='window' and
                 white.get('lastClr','').upper()=='FFFFFF'))
                or fill is None or fill.tag!=qn('a:solidFill') or len(fill)!=1
                or fill[0].tag!=qn('a:schemeClr') or fill[0].get('val')!='phClr' or len(fill[0])):
            raise ValueError('Unsupported theme background')


def check_text_style(obj):
    """不识别的排版会增删可见字符或改变方向。包括没有正文但带域或项目符号的段落。"""
    if obj.xpath('./p:txBody//a:fld|./p:txBody//a:buChar|./p:txBody//a:buAutoNum'
                 '|./p:txBody//a:buBlip|./p:txBody//a:br|./p:txBody//a:hlinkClick'
                 '|./p:txBody//*[local-name()="AlternateContent" or local-name()="m"]'):
        raise ValueError('Unsupported break, field, bullet, hyperlink or equation')
    body = one(obj,'./p:txBody/a:bodyPr')
    if (body.get('vert','horz')!='horz' or int(body.get('rot','0')) or int(body.get('numCol','1'))!=1
            or any(body.get(k,'0') not in ('0','false') for k in
                   ('anchorCtr','upright','rtlCol','fromWordArt','spcFirstLastPara'))
            or body.xpath('./a:prstTxWarp[@prst!="textNoShape"]')):
        raise ValueError('Unsupported text orientation, columns or warp')
    if obj.xpath('./p:txBody/a:lstStyle/*'):
        raise ValueError('Inherited list styles require a desktop export')
    for p in obj.xpath('./p:txBody/a:p/a:pPr'):
        if (any(int(p.get(k,'0')) for k in ('marL','marR','indent','lvl'))
                or p.get('rtl','0') not in ('0','false') or p.get('fontAlgn','auto')!='auto'
                or p.xpath('./a:defRPr[* or @*]')):
            raise ValueError('Unsupported paragraph indent, direction or inherited text style')


class Sheet:
    """仅使用实际幻灯片尺寸和独立记录的画布宽高解开单位换算。"""
    def __init__(self,deck,w,h,profile):
        if profile not in ('standard','libreoffice'):
            raise ValueError('Unknown layout profile')
        self.previous = None
        self.miters = deque()
        self.next_id = None
        self.profile = profile
        self.w,self.h = w,h
        self.emu = deck.slide_width/WIDTH
        if abs(deck.slide_height/self.emu-HEIGHT)>.01:
            raise ValueError('Expected a 16:9 presentation')
        self.ox,self.oy,pw,ph = slide_bounds(w/h)
        self.sx,self.sy = pw/w,ph/h
        self.scale = min(deck.slide_width/w,deck.slide_height/h)*.965
        if profile=='standard':
            self.sx = self.sy = self.scale/self.emu
            self.ox,self.oy = (WIDTH-self.sx*w)/2,(HEIGHT-self.sy*h)/2
        self.root = ET.Element('svg',xmlns=SVG,width=num(w),height=num(h),viewBox=f'0 0 {num(w)} {num(h)}')

    def xy(self,x,y):
        return ((x/self.emu-self.ox)/self.sx,(y/self.emu-self.oy)/self.sy)

    def covered(self,x,y,width):
        # 奇数宽度的半宽会被写入器取整，方片中心相差 0.5 EMU。即使原坐标
        # 完全重合，也须核实 SVG 实际输出的小数位，不能靠放宽容差判定覆盖。
        if width%2:
            return False
        center = self.xy(x,y)
        left = self.xy(x-width//2,y-width//2)
        right = self.xy(x+width//2,y+width//2)
        stroke = Decimal(num(width/self.scale))
        return stroke>0 and all(2*(Decimal(num(c))-Decimal(num(a)))==stroke==Decimal(num(b-a))
                                for c,a,b in zip(center,left,right))

    def paint(self,props,wire=False):
        style = {'fill':'none' if wire else solid(props)}
        lines = props.xpath('./a:ln')
        if lines and solid(lines[0])!='none':
            ln = lines[0]
            if (ln.get('cmpd','sng')!='sng' or ln.get('algn','ctr')!='ctr'
                    or ln.xpath('./a:round|./a:bevel|./a:miter')):
                raise ValueError('Unsupported compound stroke, alignment or join')
            if ln.xpath('./a:prstDash[@val!="solid"]|./a:custDash'
                        '|./a:headEnd[@type!="none"]|./a:tailEnd[@type!="none"]'):
                raise ValueError('Dashes or native endpoint markers require a desktop export')
            cap = {'rnd':'round','sq':'square','flat':'butt'}[ln.get('cap','flat')]
            if cap!='butt':
                style.update(stroke_linecap=cap)
            style.update(stroke=solid(ln),stroke_width=int(ln.get('w'))/self.scale)
        return style

    def span(self,run):
        face = run.font.name
        font = run.font
        if not face or face.startswith('+') or not font.size:
            raise ValueError('Missing explicit font family or size')
        prop = run._r.rPr
        if (prop.get('u','none')!='none' or prop.get('strike','noStrike')!='noStrike'
                or prop.get('cap','none')!='none' or prop.get('kumimoji','0') not in ('0','false')
                or prop.xpath('./a:ln|./a:highlight|./a:rtl')):
            raise ValueError('Unsupported text decoration')
        if prop.get('spc') not in ('0',None):
            raise ValueError('Use the canonical editable deck, not a renderer-specific tracking probe')
        shift = int(prop.get('baseline','0'))/100000
        em = font.size/self.scale
        if shift and self.profile=='libreoffice':
            em *= .58
            shift /= .58
        # PPT 以 0.01 pt 储存。只在一个量化间隔内吸附至常用的十分之一单位。
        if abs(round(em,1)-em)<min(.025,127.01/self.scale):
            em = round(em,1)
        style = dict(font_family=FACES.get(face,face),font_size=em,fill=solid(prop))
        style['font_weight'] = 'bold' if font.bold else 'normal'
        style['font_style'] = 'italic' if font.italic else 'normal'
        if shift:
            style['baseline_shift'] = ('sub' if abs(shift+.2)<1e-5 else
                                       'super' if abs(shift-.4)<1e-5 else num(shift*em))
        return style

    def spans(self,run):
        # PowerPoint 为同一段分别保存拉丁和东亚字族。用户只改中文字体时，
        # 不能沿用旧的拉丁字族，更不能把英语和数字也换成中文后备字形。
        props = self.span(run)
        east = run._r.rPr.xpath('./a:ea/@typeface')
        family = FACES.get(east[0],east[0]) if east else props['font_family']
        if family==props['font_family'] or not CJK.search(run.text):
            yield run.text,props
            return
        if not family or family.startswith('+') or len(east)>1:
            raise ValueError('An explicit East Asian font is required')
        for han,chars in groupby(run.text,lambda ch:bool(CJK.fullmatch(ch))):
            yield ''.join(chars),dict(props,font_family=family) if han else props

    def text(self,q):
        frame = q.text_frame
        if frame.vertical_anchor!=MSO_ANCHOR.MIDDLE:
            raise ValueError('Expected vertically centered text')
        if frame.word_wrap is not False or frame.auto_size not in (None,MSO_AUTO_SIZE.NONE):
            raise ValueError('Text wrapping and auto-fit require a desktop export')
        if '\t' in q.text or q._element.xpath('.//a:lnSpc|.//a:spcBef|.//a:spcAft'):
            raise ValueError('Unsupported tab or paragraph spacing')
        if len(frame.paragraphs)!=1 or any([frame.margin_top,frame.margin_left,
                                             frame.margin_right,frame.margin_bottom]):
            raise ValueError('Expected a single, margin-free paragraph')
        para = frame.paragraphs[0]
        anchor = {PP_ALIGN.CENTER:'middle',PP_ALIGN.LEFT:'start',PP_ALIGN.RIGHT:'end'}[para.alignment]
        runs = list(para.runs)
        if not runs or ''.join(r.text for r in runs)!=q.text:
            raise ValueError('Unsupported break or text field')
        spans = [part for r in runs for part in self.spans(r)]
        base = next((s for _,s in spans if 'baseline_shift' not in s),None)
        if base is None:
            raise ValueError('Missing normal baseline')
        angle = (q.rotation+180)%360-180
        theta = math.radians(angle)
        c,s = math.cos(theta),math.sin(theta)
        # 与写入器相反，以当前文本框中心、实际宽高、转角和段落对齐解算锚点。
        # 位置取自原生文本框。即便对象名称仍是旧标签也必须显示用户的新文字。
        em = q.height/self.scale/1.4
        u = {'middle':0,'start':.5,'end':-.5}[anchor]*q.width/self.scale
        v = -em*(.37 if re.search('[一-龥]',q.text) else .345)
        x,y = self.xy(q.left,q.top)
        x += q.width/self.scale/2-u*c+v*s
        y += q.height/self.scale/2-u*s-v*c
        element = emit(self.root,'text',x=x,y=y,text_anchor=anchor,**base)
        if q.text.strip(' ')!=q.text or '  ' in q.text:
            element.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
        if angle:
            element.set('transform',f'rotate({num(angle)} {num(x)} {num(y)})')
        previous = None
        for text,style in spans:
            if style==base:
                if previous is None:
                    element.text = (element.text or '')+text
                else:
                    previous.tail = (previous.tail or '')+text
            else:
                previous = emit(element,'tspan',**style)
                previous.text = text

    def custom(self,q,props):
        item = one(props,'./a:custGeom/a:pathLst/a:path')
        w,h = int(item.get('w')),int(item.get('h'))
        ops = {'moveTo':('M',1),'lnTo':('L',1),'cubicBezTo':('C',3),'close':('Z',0)}
        path = []
        for step in item:
            kind = ET.QName(step).localname
            if kind not in ops or len(step)!=ops[kind][1]:
                raise ValueError('Unsupported freeform path')
            path.append(ops[kind][0])
            for pt in step:
                x,y = int(pt.get('x')),int(pt.get('y'))
                if (not w and x) or (not h and y):
                    raise ValueError('Degenerate freeform')
                xy = self.xy(q.left+x*q.width/(w or 1),q.top+y*q.height/(h or 1))
                path.append(' '.join(map(num,xy)))
        paint = self.paint(props)
        if ((paint['fill']!='none' and item.get('fill','norm')!='norm') or
                ('stroke' in paint and item.get('stroke','1') not in ('1','true'))):
            raise ValueError('Unsupported freeform fill or stroke override')
        emit(self.root,'path',d=' '.join(path),**paint)

    def add(self,q):
        obj = q._element
        kind = ET.QName(obj).localname
        if kind not in ('sp','cxnSp'):
            raise ValueError('Unsupported picture, chart or group')
        if obj.xpath('.//p:cNvPr[@hidden="1" or @hidden="true"]'):
            raise ValueError('Hidden objects require a desktop export')
        previous,self.previous = self.previous,None
        props = one(obj,'./p:spPr')
        if obj.xpath('./p:txBody'):
            check_text_style(obj)
        if (obj.xpath('.//a:scene3d|.//a:sp3d|.//p:ph|./p:spPr/a:pattFill') or
                (not props.xpath('./a:ln') and obj.xpath('./p:style/a:lnRef[@idx!="0"]'))):
            raise ValueError('Unsupported 3D, placeholder, pattern or inherited outline')
        if obj.xpath('.//a:outerShdw|.//a:innerShdw|.//a:prstShdw|.//a:gradFill|.//a:blipFill'
                     '|.//a:effectLst/*|.//a:effectDag|.//a:effectRef[@idx!="0"]'):
            raise ValueError('Unsupported effect, gradient or picture')
        if kind!='cxnSp':
            if props.xpath('./a:xfrm[@flipH="1" or @flipH="true" or @flipV="1" or @flipV="true"]'):
                raise ValueError('Unsupported shape flip')
            # 只认紧跟完整折线、编号和顺序都吻合的补片。其余图元照常绘制。
            if self.miters and self.next_id==q.shape_id and q.name==self.miters[0][0]:
                _,expected = self.miters.popleft()
                self.next_id += 1
                if expected and original_miter(q,*expected):
                    return
            else:
                self.miters.clear()
        if kind=='cxnSp':
            if q.rotation or one(props,'./a:prstGeom').get('prst')!='line':
                raise ValueError('Expected a straight native connector')
            x1,y1 = self.xy(q.begin_x,q.begin_y)
            x2,y2 = self.xy(q.end_x,q.end_y)
            style = self.paint(props,True)
            tag = re.fullmatch(r'Wire (L\d+) segment (\d+)',q.name)
            if not tag:
                self.miters.clear()
                emit(self.root,'line',x1=x1,y1=y1,x2=x2,y2=y2,**style)
                return
            # 只有原生名称表明同一折线、相邻编号、实测接点和样式完全相同才能合并。
            # 用户独立移动、改色或改笔宽后自动断开。不能把两条碰巧相接的线粘在一起。
            seq = int(tag[2])
            merged = previous and previous[:4]==(tag[1],seq,(q.begin_x,q.begin_y),style)
            if merged:
                path = previous[4]
                path.set('d',path.get('d')+f' L{num(x2)} {num(y2)}')
            else:
                path = emit(self.root,'path',d=f'M{num(x1)} {num(y1)} L{num(x2)} {num(y2)}',**style)
            # 名称、顺序或对象编号不连续就放弃去重。仍可辨识的折线逐个接点核实，
            # 例如用户只改第一段的颜色，首个直角重新绘制补片，后续直角不受影响。
            if not previous or previous[:2]!=(tag[1],seq) or self.next_id!=q.shape_id:
                self.miters.clear()
                self.next_id = q.shape_id if seq==1 else None
            elif self.profile=='standard':
                prev = previous[5]
                if (prev.width==0 and q.height==0) or (prev.height==0 and q.width==0):
                    width = q.line.width
                    expected = None
                    if (merged and 'stroke' in style and 'stroke_linecap' not in style
                            and 0<width<=min(prev.width+prev.height,q.width+q.height)
                            and self.covered(q.begin_x,q.begin_y,width)):
                        expected = (q.begin_x,q.begin_y,width,style['stroke'])
                    self.miters.append((tag[1]+'-miter',expected))
            if self.next_id is not None:
                self.next_id += 1
            self.previous = (tag[1],seq+1,(q.end_x,q.end_y),style,path,q)
        elif q.has_text_frame and q.text:
            if not obj.xpath('./p:nvSpPr/p:cNvSpPr[@txBox="1" or @txBox="true"]') or solid(props)!='none':
                raise ValueError('Expected a plain native text box')
            if 'stroke' in self.paint(props):
                raise ValueError('Unsupported text box outline')
            self.text(q)
        elif q.rotation:
            raise ValueError('Unsupported shape transform')
        elif props.xpath('./a:custGeom'):
            self.custom(q,props)
        else:
            k = one(props,'./a:prstGeom').get('prst')
            x,y = self.xy(q.left,q.top)
            r,b = self.xy(q.left+q.width,q.top+q.height)
            w,h = r-x,b-y
            paint = self.paint(props)
            if k in ('rect','roundRect'):
                radius = min(w,h)*q.adjustments[0] if k=='roundRect' else 0
                emit(self.root,'rect',x=x,y=y,width=w,height=h,rx=radius,**paint)
            elif k=='ellipse':
                emit(self.root,'ellipse',cx=x+w/2,cy=y+h/2,rx=w/2,ry=h/2,**paint)
            elif k=='diamond':
                emit(self.root,'polygon',points=' '.join(num(v) for v in
                    (x+w/2,y,r,y+h/2,x+w/2,b,x,y+h/2)),**paint)
            else:
                raise ValueError(f'Unsupported preset {k}')


def print_svg(deck,index,size,profile='libreoffice'):
    slide = deck.slides[index]
    require_unique_ids(slide,index+1)
    try:
        check_layers(slide)
    except (ValueError,KeyError,TypeError) as exc:
        raise ValueError(f'Page {index+1}: {exc}') from exc
    sheet = Sheet(deck,*size,profile)
    for q in slide.shapes:
        try:
            sheet.add(q)
        except (ValueError,IndexError,TypeError,KeyError,AttributeError) as exc:
            raise ValueError(f'Page {index+1} object {q.shape_id}: {exc}') from exc
    return ET.tostring(sheet.root,encoding='UTF-8',xml_declaration=True)


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf8')


def validate(layout,count,scale):
    if not isinstance(layout,dict) or set(layout)!={'profile','canvases'}:
        raise ValueError('Layout must only contain a profile and canvas sizes')
    profile = layout['profile']
    sizes = layout['canvases']
    if profile not in ('standard','libreoffice') or not isinstance(sizes,list) or not count or len(sizes)!=count:
        raise ValueError('Wrong profile or slide count')
    for pair in sizes:
        if not isinstance(pair,list) or len(pair)!=2 or any(
                type(n) not in (float,int) or not 0<n<=100000 for n in pair):
            raise ValueError('Invalid canvas size')
        w,h = pair
        if type(scale) not in (int,float) or not 1<=scale<=12 or min(w,h)*scale<1 or max(w,h)*scale>32768 or w*h*scale**2>64000000:
            raise ValueError('Choose dimensions and scale within 64 megapixels and 32768 per axis')
    return sizes


def prepare(sources,folder,profile):
    """模板只保存每页宽高与单位约定。排版器无需读取原图、文字、对象位置或截图。"""
    from editable_pptx import export
    ppt = folder/'editable.pptx'
    records = export(sources,ppt,libreoffice=profile=='libreoffice',name_paths=True)
    layout = dict(profile=profile,canvases=[p['canvas'] for p in records])
    dump(folder/'canvas.json',layout)
    return ppt,layout


def binding(ppt,layout,folder,scale,svg_only=False):
    """避免改过 PPT 后错验旧图片。只记录文件摘要，不复制画面、路径或原始标签。"""
    suffixes = ('svg',) if svg_only else ('svg','pdf','png')
    pages = [{s:digest(folder/f'page{i+1:03}.{s}') for s in suffixes}
             for i in range(len(layout['canvases']))]
    return dict(pptx=digest(ppt),layout=layout,scale=scale,pages=pages)


def render(ppt,layout,folder,scale=3,svg_only=False):
    deck = Presentation(ppt)
    sizes = validate(layout,len(deck.slides),scale)
    binary = None if svg_only else shutil.which('rsvg-convert')
    if not svg_only and not binary:
        raise RuntimeError('Install librsvg (rsvg-convert) or choose --svg-only')
    for index,size in enumerate(sizes):
        page = folder/f'page{index+1:03}'
        svg = print_svg(deck,index,size,layout['profile'])
        page.with_suffix('.svg').write_bytes(svg)
        if not svg_only:
            # PNG 与 PDF 都从刚读取的 PPTX 原生对象生成，PDF 不经过 PNG。
            for suffix,extra in (('png',['-w',str(round(size[0]*scale))]),('pdf',[])):
                dest = page.with_suffix('.'+suffix)
                subprocess.run([binary,*extra,'-f',suffix,'-o',str(dest)],input=svg,
                               check=True,timeout=90)
                if not dest.is_file() or dest.stat().st_size==0:
                    raise ValueError(f'Missing generated {dest.name}')
    dump(folder/'render.json',binding(ppt,layout,folder,scale,svg_only))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode',required=True)
    create = modes.add_parser('create',help='Create a canonical editable deck and separate print files')
    create.add_argument('folder',type=Path)
    create.add_argument('sources',nargs='+',type=Path)
    create.add_argument('--profile',choices=('standard','libreoffice'),default='standard')
    again = modes.add_parser('render',help='Re-typeset a supported deck after editing it')
    again.add_argument('ppt',type=Path)
    again.add_argument('folder',type=Path)
    again.add_argument('--canvas',type=Path,help='Defaults to canvas.json beside the presentation')
    for op in (create,again):
        op.add_argument('--scale',type=float,default=3,help='PNG scale, 1 to 12')
        op.add_argument('--svg-only',action='store_true')
    args = parser.parse_args(argv)
    output = args.folder.absolute()
    if output.exists():
        raise FileExistsError('Use a new output directory')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)/'files'
        stage.mkdir()
        if args.mode=='create':
            ppt,layout = prepare(args.sources,stage,args.profile)
        else:
            ppt = args.ppt
            layout = json.loads((args.canvas or ppt.with_name('canvas.json')).read_text('utf8'))
        render(ppt,layout,stage,args.scale,args.svg_only)
        stage.rename(output)
    print(f'Print rendering only. Review fonts, page edges and controls separately in your slide editor. {output}')


if __name__=='__main__':
    main()
