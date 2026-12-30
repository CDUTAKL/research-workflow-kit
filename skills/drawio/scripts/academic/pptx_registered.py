"""Bind a named PDF CJK face to its local registered family, style and actual outlines."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import io
import math
import re
import shutil
import subprocess
import unicodedata
from xml.etree import ElementTree as ET

from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.ttLib import TTFont
import pymupdf as fitz

from pptx_labels import CJK, CJK_FONTS, named_cjk_changes, visible


class _MixedCoverage(ValueError):
    """合并字样中存在缺字或多种字体。允许缩小到同一标签重新取证。"""


def _italic(font):
    """比对字库自身的斜体声明。子集允许省略可选表，但不能和保留的字段矛盾。"""
    italic = bool(font['head'].macStyle & 2)
    if 'OS/2' in font:
        flags = font['OS/2'].fsSelection
        # bit 0 为 italic，bit 6 为 regular。bit 9 的 oblique 不能当作已证实的正体或斜体。
        if bool(flags & 1)!=italic or flags & 512 or (italic and flags & 64):
            raise ValueError('Conflicting italic or oblique flags')
    if 'post' in font:
        angle = font['post'].italicAngle
        if not math.isfinite(angle) or bool(angle)!=italic:
            raise ValueError('Conflicting italic angle')
    return italic


def _id(name):
    # 只允许消除 PDF 规范的六个大写字母子集前缀。保留真实 PostScript 名中的所有字符。
    return re.sub(r'^[A-Z]{6}\+', '', name)


def _path(units,width,pen):
    # 舍弃子集内的字形编号，保留字宽、单位与展开后的路径。整数与完全相等的
    # 浮点数采用一致表示，不允许对控制点取整或通过轮廓相近推断身份。
    if not pen.value or not (0<units<=16384 and 0<width<=4*units):
        raise ValueError('Empty or invalid glyph')
    commands = [(op,[None if p is None else tuple(map(float,p)) for p in points])
                for op,points in pen.value]
    key = float(units),float(width),commands
    return sha256(repr(key).encode()).hexdigest(),width/units


def _sfnt(font,name,glyphs):
    if name=='.notdef' or 'fvar' in font:
        raise ValueError('Unsupported variable or missing glyph')
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return _path(font['head'].unitsPerEm,font['hmtx'][name][0],pen)


def _style(family,bold,italic,letters):
    """独立排指定字重的字样。系统菜单的“普通”和实际排版器选择的字体面可能不同。"""
    tool = shutil.which('rsvg-convert')
    if not tool or not re.fullmatch(r'[\w .\-]{1,128}',family) or not 0<len(letters)<=200:
        raise ValueError('Untrusted or unavailable font probe')
    node = ET.Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(80*len(letters)+80),height='100')
    ET.SubElement(node,'text',{'x':'20','y':'72','font-size':'40','font-family':family,
                             'font-weight':'bold' if bold else 'normal',
                             'font-style':'italic' if italic else 'normal'}).text = letters
    raw = subprocess.check_output([tool,'-f','pdf'],input=ET.tostring(node,encoding='utf8'),
                                  timeout=5,stderr=subprocess.DEVNULL)
    with fitz.open(stream=raw,filetype='pdf') as doc:
        spans = doc[0].get_texttrace()
        names = {_id(s['font']) for s in spans}
        if len(names)!=1 or ''.join(chr(c[0]) for s in spans for c in s['chars'])!=letters:
            raise _MixedCoverage('Cannot identify one independently rendered font face')
        return names.pop()


def _local(family,ps,letters):
    # fontconfig 可能在查询失败时给出另一个字体，故只用它寻找字库文件。
    # 字族、PostScript 名和字形证据一律从相同 TTC 索引的真实 name/cmap 表读取。
    binary = shutil.which('fc-match')
    if not binary or not re.fullmatch(r'[\w.\-]{1,128}',ps):
        raise ValueError('Unavailable exact PostScript name')
    path,index = subprocess.check_output(
        [binary,'--format','%{file}\n%{index}\n','--',':postscriptname='+ps],
        text=True,encoding='utf8',timeout=3,stderr=subprocess.DEVNULL).splitlines()
    with TTFont(path,fontNumber=int(index),lazy=True) as font:
        def names(*ids):
            return {r.toUnicode() for r in font['name'].names if r.nameID in ids}
        def normalized(s):
            return unicodedata.normalize('NFC',s).casefold()
        if (names(6)!={ps} or normalized(family) not in {normalized(f) for f in names(1,16)}
                or not names(4)):
            raise ValueError('PostScript registration does not identify requested family')
        meta = dict(family=family,postscript=ps,fullName=font['name'].getDebugName(4),
                    weight=font['OS/2'].usWeightClass,italic=_italic(font))
        if not letters:
            return meta,{}
        cmap,glyphs = font.getBestCmap() or {},font.getGlyphSet()
        if any(ord(c) not in cmap for c in letters):
            raise _MixedCoverage('Requested characters missing from local font')
        return meta,{c:_sfnt(font,cmap[ord(c)],glyphs) for c in letters}


@lru_cache(maxsize=96)
def _expected(family,bold,italic,letters):
    ps = _style(family,bold,italic,letters)
    info,shapes = _local(family,ps,letters)
    if info['italic']!=italic:
        raise ValueError('Synthetic or incorrect italic face')
    if not bold and info['weight']>=600:
        raise ValueError('Heavy face selected for a regular run')
    if bold:
        # 部分字库仅有 Light 和 Medium。须证实加粗请求确实选中了更重的独立字体面，
        # 不按名称后缀猜测，也不允许用同一常规字形替代加粗字形。
        regular = _style(family,False,italic,letters)
        if ps==regular or info['weight']<=_local(family,regular,'')[0]['weight']:
            raise ValueError('Bold does not select a heavier registered face')
    return info,shapes


def _mapping(doc,xref):
    """同名 PDF 可嵌入多个独立子集。只在明确的 Identity-H 逐字映射中消歧。"""
    kind,desc = doc.xref_get_key(xref,'DescendantFonts')
    descendant = re.fullmatch(r'\[\s*(\d+)\s+\d+\s+R\s*\]',desc)
    if kind!='array' or not descendant:
        raise ValueError('Unsupported descendant fonts')
    gid = doc.xref_get_key(int(descendant[1]),'CIDToGIDMap')
    if gid not in (('null','null'),('name','/Identity')):
        raise ValueError('Unsupported CID to glyph mapping')
    return _unicode_map(doc,xref)


def _unicode_map(doc,xref,*,single=False):
    typ,ref = doc.xref_get_key(xref,'ToUnicode')
    if typ!='xref':
        raise ValueError('No explicit ToUnicode')
    data = doc.xref_stream(int(ref.split()[0]))
    if len(data)>2000000 or b'beginbfrange' in data or b'usecmap' in data:
        raise ValueError('Unsupported ambiguous CMap')
    if single and (data.count(b'begincodespacerange')!=1 or not re.search(
            rb'\b1\s+begincodespacerange\s*<00>\s*<[Ff]{2}>\s*endcodespacerange',data)):
        raise ValueError('No simple one-byte codespace')
    digits = rb'{2}' if single else rb'{4}'
    groups = re.findall(rb'(\d+)\s+beginbfchar\b(.*?)\bendbfchar',data,re.S)
    table = {}
    for count,items in groups:
        pairs = re.findall(rb'<([a-fA-F\d]'+digits+rb')>\s*<([a-fA-F\d]{4}(?:[a-fA-F\d]{4})?)>',items)
        if int(count)!=len(pairs):
            raise ValueError('Incomplete CMap')
        for code,text in pairs:
            cid = int(code,16)
            char = bytes.fromhex(text.decode('ascii')).decode('utf-16-be')
            if cid in table or len(char)!=1:
                raise ValueError('Ambiguous CID')
            table[cid] = char
    if not table:
        raise ValueError('No unambiguous CMap')
    return table


def _subset(doc,xref,ext,indices,info,*,single=False):
    raw = doc.extract_font(xref)[-1]
    if not raw or len(raw)>16000000:
        raise ValueError('Invalid embedded subset')
    if ext=='ttf':
        with TTFont(io.BytesIO(raw),lazy=True) as font:
            if single:
                # 只接受实际证实的单字节内嵌 TTF。PDF 代码、嵌入 cmap、MuPDF
                # 给出的 GID 三者都要一致，不外推到 Type 1 / 多映射 / 编码差异表。
                cmap, = font['cmap'].tables
                if ((cmap.platformID,cmap.platEncID,cmap.format)!=(1,0,0)
                        or any(font.getGlyphID(cmap.cmap[gid])!=gid for gid in indices)
                        or not any(n.nameID==6 for n in font['name'].names)
                        or not any(n.nameID in (1,16) for n in font['name'].names)):
                    raise ValueError('Unproven embedded font or simple glyph map')
            # Cairo 子集可能完全省略这些表。若仍有登记信息，则冲突必拒绝。
            # 即使字符碰巧共用字形，也不能把错误字族或粗细当作正确的字体面。
            if _italic(font)!=info['italic']:
                raise ValueError('Embedded subset declares a different italic style')
            if 'OS/2' in font and font['OS/2'].usWeightClass!=info['weight']:
                raise ValueError('Embedded subset declares a different weight')
            if 'name' in font:
                ps = {_id(r.toUnicode()) for r in font['name'].names if r.nameID==6}
                if ps and ps!={info['postscript']}:
                    raise ValueError('Embedded subset declares a different PostScript face')
                families = {unicodedata.normalize('NFC',_id(r.toUnicode())).casefold()
                            for r in font['name'].names if r.nameID in (1,16)}
                if families and unicodedata.normalize('NFC',info['family']).casefold() not in families:
                    raise ValueError('Embedded subset declares a different family')
            order,glyphs = font.getGlyphOrder(),font.getGlyphSet()
            return {gid:_sfnt(font,order[gid],glyphs) for gid in indices}
    if ext!='cid':
        raise ValueError('Unsupported subset format')
    subset = CFFFontSet()
    subset.decompile(io.BytesIO(raw),None)
    font = subset[0]
    if 'ItalicAngle' in font.rawDict and bool(font.ItalicAngle)!=info['italic']:
        raise ValueError('Embedded CFF declares a different italic style')
    units = 1/font.FontMatrix[0]
    if list(font.FontMatrix)!=[1/units,0,0,1/units,0,0]:
        raise ValueError('Nontrivial CID transformation')
    signatures = {}
    for gid in indices:
        glyph,pen = font.CharStrings[font.charset[gid]],RecordingPen()
        glyph.draw(pen)
        signatures[gid] = _path(units,glyph.width,pen)
    return signatures


def _symbol(ch):
    return unicodedata.category(ch).startswith('S')


def _embedded(page,info,*,single=False,cache=None):
    """逐字绑定实际 PDF 文本、字形编号和字体资源。同一字出现多次时必须每次都一致。"""
    ps = info['postscript']
    uses = defaultdict(list)
    for span in page.get_texttrace():
        if _id(span['font'])!=ps:
            continue
        for code,gid,_,box in span['chars']:
            ch = chr(code)
            if not CJK.fullmatch(ch) and not (single and _symbol(ch)):
                continue
            if gid<=0 or span['wmode']!=0 or span['type']!=0 or span['opacity']!=1:
                raise ValueError('Unsupported text appearance')
            axis = {(1,0):0,(0,1):1,(0,-1):1}[tuple(span['dir'])]
            uses[gid,ch].append((box[axis+2]-box[axis])/span['size'])
    fonts = {(x,ext,kind,encoding) for x,ext,kind,name,_,encoding,*_ in page.get_fonts(full=True)
             if _id(name)==ps}
    if single:
        resource, = fonts
        x,ext,kind,encoding = resource
        if ((ext,kind,encoding)!=('ttf','TrueType','')
                or page.parent.xref_get_key(x,'Encoding')[0]!='null'):
            raise ValueError('Ambiguous or unsupported simple font')
        resources = {(x,ext)}
    else:
        resources = {(x,ext) for x,ext,_,encoding in fonts if encoding=='Identity-H'}
    if not resources or len(resources)>64 or len(uses)>4096:
        raise ValueError('Unknown or excessive font resources')
    matched = defaultdict(set)
    for xref,ext in resources:
        cmap = _unicode_map(page.parent,xref,single=True) if single else (
            _mapping(page.parent,xref) if len(resources)>1 else None)
        pairs = [(g,c) for g,c in uses if cmap is None or cmap.get(g)==c]
        indices = frozenset(gid for gid,_ in pairs)
        # 一份只读试排 PDF 内多页可能共享同一个字体对象。只缓存该资源的字形，
        # 每页实际使用的字符、映射、字宽和位置仍重新核实。禁止跨文档借用同号资源。
        if single and cache is not None and len(indices)<=400:
            if cache.get('document') is not page.parent:
                cache.clear()
                cache['document'] = page.parent
            slot = (xref,ps,info['family'],info['weight'],info['italic'],indices)
            if slot in cache:
                signatures = cache[slot]
            else:
                signatures = _subset(page.parent,xref,ext,indices,info,single=True)
                if len(cache)<=32:
                    cache[slot] = signatures
        else:
            signatures = _subset(page.parent,xref,ext,indices,info,single=single)
        for gid,ch in pairs:
            matched[gid,ch].add(signatures[gid])
    results = defaultdict(set)
    for key,widths in uses.items():
        if len(matched[key])!=1:
            raise ValueError('Unresolved or conflicting embedded glyph')
        sig,advance = next(iter(matched[key]))
        # 内嵌字体的字宽必须与字库逐单位相同，PDF 显示宽度另核对至千分之一 em。
        if any(not math.isclose(w,advance,abs_tol=.001) for w in widths):
            raise ValueError('PDF advance differs from embedded width')
        results[key[1]].add((sig,advance))
    return results


def registered_verifier(page,labels,*,office=False,cache=None):
    """只为可见的实名中文请求建立证据，匿名 CFF 仍交给原有检查。"""
    requests,by_label = defaultdict(set),defaultdict(set)
    specs = {}
    for label in labels:
        styles = []
        for run in label['runs']:
            family = run.get('cjkFamily') or run['family']
            style = family,run.get('bold',False),run.get('italic',False)
            letters = set(CJK.findall(run['text']))
            if office and run.get('cjkFamily'):
                letters.update(c for c in run['text'] if _symbol(c))
            requests[style].update(letters)
            by_label[label['shape'],style].update(letters)
            styles.extend([(style,bool(run.get('cjkFamily')))]*len(visible(run['text'])))
        specs[label['shape']] = styles
    local,embedded = {},{}
    mixed,isolated,attempts = set(),{},defaultdict(int)

    def expected_for(shape,style):
        # 保留每页最多 32 个批量请求。只有缺字或字样混用多种字体才按标签拆分。
        # 字族登记、字重、斜体、资源、超时等失败不能借重试消除。
        if style not in local:
            local[style] = None
            if len(local)<=32:
                try:
                    local[style] = _expected(*style,''.join(sorted(requests[style])))
                except _MixedCoverage:
                    mixed.add(style)
        if style not in mixed:
            return local[style]
        letters = by_label[shape,style]
        if not 0<len(letters)<=64 or letters==requests[style]:
            return None
        # 必须保留本标签同样式的所有字符，不能逐字挑选。相同字样连失败也复用，
        # 一页最多新增 8 次核验，一个富文本标签最多新增 2 次。
        key = style,''.join(sorted(letters))
        if key not in isolated and len(isolated)<8 and attempts[shape]<2:
            attempts[shape] += 1
            isolated[key] = None
            isolated[key] = _expected(*style,key[1])
        return isolated.get(key)

    def verify(label,got):
        checked,faults,faces = [],[],{}
        symbols = []
        for i,((style,explicit),g) in enumerate(zip(specs[label['shape']],got,strict=True),1):
            ch,ps = g['c'],_id(g['font'])
            symbol = office and explicit and _symbol(ch)
            if not symbol and (not CJK.fullmatch(ch) or re.fullmatch(r'CairoFont-\d+-\d+',ps)
                               or (not explicit and CJK_FONTS.search(ps))):
                continue
            reason = 'registration-or-style-unproven'
            try:
                evidence = expected_for(label['shape'],style)
                if evidence is None:
                    raise ValueError('Unresolved font registration or probe limit')
                info,expected = evidence
                reason = 'different-postscript-face'
                if ps!=info['postscript']:
                    raise ValueError('Different font or weight')
                reason = 'embedded-mapping-or-metrics-unproven'
                # 不同字样可解析到不同登记名，不能据相同菜单名共用嵌入字形证据。
                key = style,ps
                if key not in embedded:
                    embedded[key] = None
                    embedded[key] = _embedded(page,info,single=office,cache=cache)
                if not embedded[key]:
                    raise ValueError('No provable embedded character')
                reason = 'glyph-or-width-differs'
                if embedded[key].get(ch)!={expected[ch]}:
                    raise ValueError('Glyph or width differs')
                faces[ps] = info
                (symbols if symbol else checked).append(i)
            except Exception:
                # 不可读取、映射冲突、缺字或不同字形都必须留待复核，禁止按相似名字兜底。
                faults.append(dict(index=i,character=ch,expected=style[0],actual=ps,reason=reason))
        proof = dict(method='registered-name-and-glyph',characters=len(checked),indices=checked,
                     faces=list(faces.values()),unverified=faults)
        if office:
            proof.update(method='registered-simple-ttf',symbolIndices=symbols)
        return proof
    return verify


def office_verifier(page,labels,*,cache=None):
    """只在原先已被实名冲突拦截的标签上取证，不修改普通标签或原生渲染设置。"""
    active = None
    def verify(label,got):
        nonlocal active
        if not named_cjk_changes(label,got):
            return dict(indices=[],unverified=[])
        if active is None:
            active = registered_verifier(page,labels,office=True,cache=cache)
        return active(label,got)
    return verify
