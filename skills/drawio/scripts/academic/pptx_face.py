"""Verify anonymous CFF and registered CJK fonts in the actual vector print PDF."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import io
import re
import shutil
import subprocess
from xml.etree import ElementTree as ET

from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
import pymupdf as fitz

from pptx_labels import CJK, CJK_FONTS, visible
from pptx_registered import registered_verifier


def print_verifiers(page,labels):
    """用原 PDF 提取真实字体资源，不以为定位而缩放的中间页作字库证据。"""
    return dict(verify_cjk=verify_anonymous(page,labels),
                verify_named=registered_verifier(page,labels))


def outlines(page):
    """CID 是子集内编号。按 PDF 的字符映射取出实际轮廓，不能用编号、字体名代替字形。"""
    fonts = {}
    for xref,ext,_,name,*_ in page.get_fonts(full=True):
        if ext!='cid':
            continue
        family = name.split('+')[-1]
        if not re.fullmatch(r'CairoFont-\d+-\d+',family):
            continue
        raw = page.parent.extract_font(xref)[-1]
        if family in fonts or not raw or len(raw)>16000000:
            return {}
        subset = CFFFontSet()
        subset.decompile(io.BytesIO(raw),None)
        fonts[family] = subset[0]
    found = defaultdict(set)
    for span in page.get_texttrace() if fonts else ():
        face = span['font']
        if face not in fonts:
            continue
        font = fonts[face]
        for code,index,*_ in span['chars']:
            text = chr(code)
            if not CJK.fullmatch(text):
                continue
            if not 0<index<len(font.charset):
                return {}
            pen = RecordingPen()
            glyph = font.CharStrings[font.charset[index]]
            glyph.draw(pen)
            if not pen.value:
                return {}
            # 比较展开后的路径与单位，不受字体子集顺序、随机前缀或子程序编号影响。
            key = (font.FontMatrix,glyph.width,pen.value)
            found[face,text].add(sha256(repr(key).encode()).hexdigest())
    return found


@lru_cache(maxsize=128)
def samples(family,bold,italic,letters):
    """独立排一个字样。仅允许本机精确匹配且字库中确有这些汉字的字族。"""
    fc,svg = shutil.which('fc-match'),shutil.which('rsvg-convert')
    if (not fc or not svg or not re.fullmatch(r'[\w .\-]{1,128}',family)
            or not CJK_FONTS.search(family.replace(' ','')) or not 0<len(letters)<=200):
        return {}
    pattern = family.replace('-',r'\-')+(':weight=bold' if bold else '')+(':slant=italic' if italic else '')
    names,path,index = subprocess.check_output(
        [fc,'--format','%{family}\n%{file}\n%{index}\n','--',pattern],text=True,encoding='utf8',
        timeout=5,stderr=subprocess.DEVNULL).splitlines()
    if family.casefold() not in {s.strip().casefold() for s in names.split(',')}:
        return {}
    with TTFont(path,fontNumber=int(index),lazy=True) as font:
        cmap = font.getBestCmap() or {}
        if not all(ord(ch) in cmap for ch in letters):
            return {}
    node = ET.Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(80*len(letters)+80),height='100')
    ET.SubElement(node,'text',{'x':'20','y':'72','font-size':'40','font-family':family,
                             'font-weight':'bold' if bold else 'normal',
                             'font-style':'italic' if italic else 'normal'}).text = letters
    data = subprocess.check_output([svg,'-f','pdf'],input=ET.tostring(node,encoding='utf8'),
                                   timeout=15,stderr=subprocess.DEVNULL)
    by_char = defaultdict(set)
    with fitz.open(stream=data,filetype='pdf') as doc:
        for (_,char),paths in outlines(doc[0]).items():
            by_char[char].update(paths)
    return by_char


def verify_anonymous(page,labels):
    """不改写 PDF 字体名称。字形缺失、重名冲突、工具不可用时保留人工复核要求。"""
    try:
        actual = outlines(page)
        if not actual:
            return None
        requested = defaultdict(set)
        keys = {}
        for label in labels:
            specs = []
            for run in label['runs']:
                family = run.get('cjkFamily') or run['family'].split(',')[0].strip(" '\"")
                style = (family,run.get('bold',False),run.get('italic',False))
                requested[style].update(CJK.findall(run['text']))
                specs.extend([style]*len(visible(run['text'])))
            keys[label['shape']] = specs
        if len(requested)>64:
            return None
        expected = {s:samples(*s,''.join(sorted(chars))) for s,chars in requested.items() if chars}
    except Exception:
        # 外部字体解析器在不同版本上可抛出不同异常。证据不足时绝不将系统回退字体判合格。
        return None

    def verify(label,got):
        expected_runs = keys[label['shape']]
        if len(expected_runs)!=len(got):
            return None
        count = 0
        for style,glyph in zip(expected_runs,got):
            ch,face = glyph['c'],glyph['font']
            if not CJK.search(ch) or CJK_FONTS.search(face):
                continue
            paths = actual.get((face,ch))
            if not paths or len(paths)!=1 or paths!=expected.get(style,{}).get(ch):
                return None
            count += 1
        return {'method':'exact-cff-outline','characters':count} if count else None
    return verify
