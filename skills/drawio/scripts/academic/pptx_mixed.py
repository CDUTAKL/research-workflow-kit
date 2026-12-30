"""Bounded native mixed-script tracking probes. No changes to source boxes or acceptance."""
import math
import re
import shutil
import struct
import subprocess
from functools import lru_cache

from fontTools.ttLib import TTFont, TTLibError
from pptx.enum.text import PP_ALIGN


# LibreOffice 的 macOS 字体菜单使用这些本地化名称。fontconfig 查找时反向使用
# 英文名，避免把一个本地化名字里的连字符误读成字号或回退到不相干的西文字体。
_OFFICE = {'Songti SC':'宋体-简', 'Heiti SC':'黑体-简', 'PingFang SC':'苹方-简'}
_CANONICAL = {value:key for key,value in _OFFICE.items()}
_EAST = re.compile(r'PingFang|Songti|Heiti|SimSun|SimHei|YaHei|Source Han|Noto (?:Sans|Serif) (?:CJK|SC|TC|HK|JP|KR)|宋体|黑体|苹方|微软雅黑|思源',re.I)


def explicit_cjk(family):
    """仅返回源文件中明确列出的首个东亚字族，不把转换器的默认值当作原图证据。"""
    for part in family.split(','):
        name = part.strip().strip("'\"")
        if _EAST.search(name):
            return _CANONICAL.get(name,name)
    return None


def office_faces(family):
    """尊重 SVG 字体顺序。首选字体就有汉字时，英文也保留该字族自己的字形。"""
    names = [s.strip().strip("'\"") for s in family.split(',') if s.strip()]
    first = names[0] if names else 'Arial'
    latin = _OFFICE.get(first, first)
    if _EAST.search(first):
        return latin,latin
    # 只有明确的东亚后备字族才写入 a:ea，不能把列表中的第二个西文字体当中文。
    east = next((s for s in names[1:] if _EAST.search(s)),None)
    if not east:
        east = '苹方-简' if first in ('Arial','Times New Roman','Helvetica','sans-serif','serif') else latin
    return latin,_OFFICE.get(east,east)


@lru_cache(maxsize=64)
def _tracking_table(family,bold,italic):
    """只读本机精确匹配的字族。工具、字体或表缺失时不推断字距，不修改字体。"""
    binary = shutil.which('fc-match')
    family = _CANONICAL.get(family,family)
    if not binary or not re.fullmatch(r'[\w .\-]{1,128}',family):
        return ()
    pattern = family.replace('-',r'\-') + (':weight=bold' if bold else '') + (':slant=italic' if italic else '')
    try:
        match = subprocess.run([binary,'--format','%{family}\n%{file}\n%{index}\n','--',pattern],
                               capture_output=True,check=True,timeout=3,encoding='utf8')
        families,path,index = match.stdout.splitlines()
        if family.casefold() not in {s.strip().casefold() for s in families.split(',')}:
            return ()
        with TTFont(path,fontNumber=int(index),lazy=True) as font:
            if 'trak' not in font:
                return ()
            horizontal = font['trak'].horizData
            if not horizontal:
                return ()
            # AAT 的普通字距档通常编号为 0，有的字体只有唯一的非零档。
            # 多档且无普通档时不猜测用户希望的风格。
            if 0 not in horizontal and len(horizontal)!=1:
                return ()
            track = horizontal[0] if 0 in horizontal else next(iter(horizontal.values()))
            units = font['head'].unitsPerEm
            if not units:
                return ()
            return tuple(sorted((n,v/units) for n,v in track.items() if n>0))
    except (OSError,subprocess.SubprocessError,TTLibError,ValueError,KeyError,TypeError,
            AssertionError,OverflowError,struct.error,EOFError):
        # 这只是试排提示。不可读的字体或缺失的工具都不应阻止原生 PPTX 导出。
        return ()


def font_tracking(family,source_size,bold=False,italic=False):
    """按原 SVG 字号线性插值，返回每字的 em 增量。没有可靠度量时返回 None。"""
    if not source_size or not math.isfinite(source_size) or source_size<=0 or not family:
        return None
    table = _tracking_table(family,bold,italic)
    if not table:
        return None
    value = table[0][1]
    for (a,va),(b,vb) in zip(table,table[1:]):
        if source_size<=a:
            break
        value = va+(vb-va)*min(1,(source_size-a)/(b-a))
        if source_size<=b:
            break
    return value if abs(value)<=.05 else None


def mixed_choices(shape,items,unit,source_run):
    """仅试排一条原始正文运行段。有脚标、富文本或无法实测的空白时保持原样。"""
    if not source_run or len(items)!=1 or source_run.get('shift') or shape.rotation not in (0,90,270):
        return
    title = items[0]
    gaps = title.get('mixedSpacing') or title.get('axisSpacing')
    para = shape.text_frame.paragraphs[0]
    if not gaps or len(para.runs)!=1 or title.get('manualReview'):
        return
    text = para.runs[0].text
    if text!=source_run.get('text') or not text or text!=text.strip():
        return
    em = source_run['size']/unit
    if not em or not math.isfinite(em):
        return
    cursor = 0
    for gap in gaps:
        idx = gap['after']
        if (not cursor<=idx<len(text)-2 or text[idx+1]!=' ' or text[idx].isspace()
                or text[idx+2].isspace() or not .05*em<gap['excessPx']<.35*em):
            return
        cursor = idx+2
    factor = font_tracking(source_run['family'],source_run.get('sourceSize'),
                           source_run.get('bold',False),source_run.get('italic',False))
    # 只有确有 AAT 表时才合并其增量。无表时保留原空格补偿，仍可沿轴方向试排。
    advance = em*(factor or 0)
    if abs(advance)>2:
        return
    anchor = {PP_ALIGN.LEFT:0,PP_ALIGN.CENTER:.5,PP_ALIGN.RIGHT:1}.get(para.alignment)
    normal = title.get('baselineCorrection',0)
    if anchor is None or abs(normal)>.32*em:
        return
    # 源排版把末字的额外字距计入总宽，LibreOffice 仅对字间计数。居中或
    # 右对齐时，必须沿阅读方向补回末尾那一份，不能一律向左移动整个框。
    direction = {0:0,90:1,270:-1}[shape.rotation]
    step = min(.12,1.25/max(1,len(text)-1))
    # 若整行补回字距后的增宽超过间隙收回量，增加一项保持当前总宽的候选。
    # 用全行统一的字距吸收小数舍入，避免末端标点越出原位置。
    neutral = sum(g['excessPx'] for g in gaps)/(len(text)-1)
    variations = [0,step,-step] if factor else [0]
    if 0<neutral<advance-step:
        variations.append(neutral-advance)
    # 只在同一字体的整行字距上微调，吸收字号量化和不同渲染器的取整误差。
    # 一个候选对全行使用同一档，不能按字调字号或为某个题目指定参数。
    for side,extra in ((0,0),(0,.5),(0,-.5),(-.375,0),(.375,0),(-.375,.5),(.375,-.5)):
        for variation in variations:
            delta = advance+variation
            along = side-anchor*advance
            dx,dy = (normal+extra,direction*along) if direction else (along,normal+extra)
            # apply_edit 先给整行加 delta，再对“原字符 + 原空格”加叠加量。
            # 负 spc 在混排交界只作用于这一对内部，故应合计两份字距，
            # 再扣除 PDF 实测的额外空隙。原有空格的字宽、字号和字符均保留。
            yield dict(tracking=round(delta*unit/127),dx=dx,dy=dy,
                       gaps={g['after']:round((delta-g['excessPx'])*unit/127) for g in gaps})
