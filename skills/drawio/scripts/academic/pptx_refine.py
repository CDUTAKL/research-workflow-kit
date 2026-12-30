"""Try bounded native text edits on temporary slides and re-render the winning deck."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import os
import re

import pymupdf as fitz
from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn

from pptx_checks import active_error, reference_frame, WIDTH, HEIGHT
from pptx_labels import CJK, text_sites
from pptx_registered import office_verifier
from pptx_fit import candidates, trial_options, ink_motion
from pptx_inktracking import retrack, trial_retrack, fit_edges


def label_groups(pages):
    """同一个文本框的正文、上标和下标共同决定能否保留一次修改。"""
    groups = defaultdict(list)
    for i,page in enumerate(pages):
        for check in page.get('checks',()):
            if 'label' in check:
                groups[i,check['shape']].append(check)
    return groups


def dominance(previous, current):
    """严格逐框比较，不能用正文收益抵消某个下标的退化。"""
    return (len(previous)==len(current) and
            all(a is not None and b is not None and b<=a for a,b in zip(previous,current)))


def protect_labels(history, pages, slide_file, next_file):
    """复验整套候选。若与单页试排不同，只恢复退化对象，恢复后的文件仍要重渲。"""
    regressions = []
    for key,items in label_groups(pages).items():
        values = [r['error'] for r in items]
        certain = all(r.get('evidence')=='matched' and r['error'] is not None for r in items)
        if key not in history:
            if certain:
                history[key] = (slide_file,values)
            continue
        source,prior = history[key]
        if certain and dominance(prior,values):
            if prior!=values:
                history[key] = (slide_file,values)
        else:
            regressions.append((key,source,prior,values))
    if regressions and next_file:
        destination = Presentation(next_file if next_file.is_file() else slide_file)
        files = {}
        for (page,shape),source,_,_ in regressions:
            if source not in files:
                files[source] = Presentation(source)
            old = next(q for q in files[source].slides[page].shapes if q.shape_id==shape)
            current = next(q for q in destination.slides[page].shapes if q.shape_id==shape)
            current._element.getparent().replace(current._element,deepcopy(old._element))
        destination.save(next_file)
    return [dict(slide=i+1,shape=s,previousRound=source.name,
                 restoredInCandidate=bool(next_file),prior=old,proposed=new)
            for (i,s),source,old,new in regressions]


def options(shape,items,unit,second=False,*,source=None):
    return candidates(_standard(shape,items,unit,second),trial_options(shape,items,unit,source,second))


def _standard(shape,items,unit,second=False):
    """只改变可编辑属性。候选范围与源字号、PDF 实测基线和空格有关，与样本内容无关。"""
    title = items[0]
    runs = shape.text_frame.paragraphs[0].runs
    gaps = title.get('mixedSpacing',())
    if second:
        # 复测仍超限的标签时缩小步长。未变化的短西文也有独立的光学候选，
        # 按基线落点从两侧试排，不能只重复首轮修改。
        for dx in (-.125,.125,-.25,.25,-.5,.5):
            for dy in (0,-.25,.25):
                yield dict(dx=dx,dy=dy)
        for percent in (-.125,.125,-.25,.25):
            for dx in (0,-.25,.25):
                for dy in (0,-.5,.5):
                    yield dict(sizePercent=percent,dx=dx,dy=dy)
        return
    if gaps and len(runs)==1:
        # 把前一个字符与原空格放在同一段，使 spc 只改变两者之间的间距。
        # 若分成两个单字符运行段，LibreOffice 会忽略段尾字距。
        for adjust in (0,-.25,.25):
            spacing = {g['after']:round((-g['excessPx']+adjust)*unit/127) for g in gaps}
            for dx,dy in ((0,0),(-.5,0),(.5,0),(0,-.5),(0,.5),(-.5,-.5),(.5,.5)):
                yield dict(dx=dx,dy=dy,gaps=spacing)
    if title.get('spacingOverflow'):
        return
    # 三字以上的连续汉字会累积多个字距误差。只在单个水平纯汉字段落
    # 试排两档对称字距及相反方向的微小平移，不拆字，不动公式和混排空格。
    # 此处用原有四个试排名额，避免大文稿挤掉其他页的候选。
    text = runs[0].text
    ideographs = (len(runs)==1 and len(text)>=3 and not shape.rotation
                   and all(CJK.fullmatch(c) for c in text))
    if ideographs:
        limit = min(.75,runs[0].font.size/unit*.03,5/(len(text)-1))
        for ratio in (1,2/3,-1,-2/3):
            spacing = int(limit*ratio*unit/127)
            if spacing:
                yield dict(tracking=spacing,dx=-spacing*127/(2*unit))
    for dx,dy in ((-.5,0),(.5,0),(0,-.5),(0,.5),(-.25,0),(.25,0),
                  (-.5,-.5),(.5,.5),(-.5,.5),(.5,-.5),(0,-1),(0,1)):
        yield dict(dx=dx,dy=dy)
    for percent in (-.25,.25,-.5,.5):
        for dx in (0,-.5,.5):
            yield dict(sizePercent=percent,dx=dx)
    # 只在上、下标的前后两个可表达的百分比和实测基线附近搜索。
    for part in items[1:]:
        if part['passed'] or 'runIndex' not in part:
            continue
        index = part['runIndex']
        run = runs[index]
        current = int(run._r.rPr.get('baseline','0'))
        wanted = part['sourceShift']*unit/run.font.size*100
        for step in (round(wanted),round(wanted)-1,round(wanted)+1):
            if not (step*current>0 and 0<abs(step*1000-current)<=1500):
                continue
            for dy in (0,-.5,.5,-1,1):
                yield dict(dy=dy,run=index,baseline=step*1000)
        for percent in (-.25,.25,-.5,.5):
            for dy in (0,-.5,.5):
                yield dict(sizePercent=percent,run=index,dy=dy)
    if len(runs)==1 and len(runs[0].text.strip())>1:
        for pixels in (-.125,.125,-.25,.25):
            yield dict(tracking=round(pixels*unit/127))
    if not gaps and not ideographs:
        for percent in (-.25,.25):
            for dy in (-.5,.5):
                yield dict(sizePercent=percent,dy=dy)


def size_limited(shape,source,choices):
    """按初始字号限制两轮累计改动。分段后仍对照同一源字，不允许按上轮字号滚动放大。"""
    # 此函数只用于 LibreOffice 试排。脚标在源文件中按实际大小记录，
    # 在幻灯片中则按 LibreOffice 的 58% 缩放规律反补。1 个字号单位为 0.01 pt。
    runs = shape.text_frame.paragraphs[0].runs
    parts = (source or {}).get('runs',())
    if len(parts)==1 and len(runs)>1:
        parts = parts*len(runs)
    nominal = []
    if len(parts)==len(runs):
        for run,part in zip(runs,parts):
            size = part.get('size')
            if not size or not run.font.size:
                nominal = []
                break
            emu = size/(.58 if part.get('shift') else 1)
            nominal.append((run.font.size,max(12700,emu)))
    for proposal in choices:
        if 'sizePercent' not in proposal:
            yield proposal
            continue
        if not nominal:
            continue
        indices = [proposal['run']] if 'run' in proposal else range(len(runs))
        factor = 1+proposal['sizePercent']/100
        # 与 apply_edit 和 python-pptx 保存字号时的整分点量化方式一致。
        for i in indices:
            current,original = nominal[i]
            result = max(12700,min(50800000,round(current*factor)))//127*127
            if abs(result-original)>.02*original+127:
                break
        else:
            yield proposal


def apply_edit(shape,choice,unit):
    """直接操作同一文本框中的原生运行段，保持全部字符和字体，禁止替换成图片。"""
    before = shape.text
    para = shape.text_frame.paragraphs[0]
    shape.left += round(choice.get('dx',0)*unit)
    shape.top += round(choice.get('dy',0)*unit)
    if 'baseline' in choice:
        para.runs[choice['run']]._r.rPr.set('baseline',str(choice['baseline']))
    if 'sizePercent' in choice:
        pool = [para.runs[choice['run']]] if 'run' in choice else para.runs
        for run in pool:
            size = round(run.font.size*(1+choice['sizePercent']/100))
            run.font.size = max(12700,min(50800000,size))
    def track(props,value):
        props.set('spc',str(int(props.get('spc','0'))+value))
    if 'tracking' in choice:
        track(para.runs[0]._r.rPr,choice['tracking'])
    if 'retrack' in choice:
        retrack(para,choice)
    if 'gaps' in choice:
        source, = para.runs
        node = source._r
        cursor = 0
        for idx,spacing in sorted(choice['gaps'].items()):
            if idx>cursor:
                prefix = deepcopy(node)
                prefix.find(qn('a:t')).text = before[cursor:idx]
                node.addprevious(prefix)
            span = deepcopy(node)
            span.find(qn('a:t')).text = before[idx:idx+2]
            track(span.rPr,spacing)
            node.addprevious(span)
            cursor = idx+2
        source.text = before[cursor:]
    if 'naturalSymbol' in choice:
        from pptx_symbols import split_symbol
        split_symbol(para,choice['naturalSymbol'])
    if shape.text!=before:
        raise ValueError('Typography probe changed native characters')


def overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


def axis_gap_probe(row):
    # 仅允许进入纠错试排，本轮失败记录和实际原生审核仍由 text_sites 判定。
    return (row.get('axisSpacing') and row.get('failure')=='PDF character outside fixed source label'
            and row.get('nativeAngle') in (90,270)
            and row.get('pdfDirections')==[row.get('sourceDirection')])


def reserve_han(shape,items,source,values,count):
    """仅重排第二批被截断的纯汉字单行候选，不增加页数或生成新的字号。"""
    if (not count or len(values)<=count or len(items)!=1 or not source or shape.rotation
            or len(source.get('runs',()))!=1 or len(shape.text_frame.paragraphs)!=1
            or len(shape.text_frame.paragraphs[0].runs)!=1):
        return values
    row = items[0]
    run = source['runs'][0]
    text = shape.text
    if (len(text)<2 or text!=row.get('sourceText') or text!=run.get('text') or run.get('shift')
            or not all(CJK.fullmatch(c) for c in text) or row.get('passed') or row.get('evidence')!='matched'
            or row.get('manualReview') or row.get('failure') or 'baselineCorrection' not in row
            or any(c.keys()-{'dx','dy','sizePercent'} for c in values)):
        return values
    # 留住原预算内的全部纯位移和瞄准实测基线的字号方案。再从已过累计字号检查的
    # 候选里提前试排纯水平微移及原位改字号，最后才组合改字号与半像素基线偏移。
    shift = row['baselineCorrection']
    def order(pair):
        i,c = pair
        if i<count and (not c.get('sizePercent') or abs(c.get('dy',0)-shift)<.0001):
            return 0
        if not c.get('dy') and (not c.get('sizePercent') or not c.get('dx')):
            return 1
        return 2
    return [c for _,c in sorted(enumerate(values),key=order)]


def refine(ppt,pages,refs,manifest,next_file,render,*,changed=(),attempted=()):
    """合并试排只用于找候选。逐个正文及上下标都改善或持平才回写，之后由主循环重新导出。"""
    source = Presentation(ppt)
    # 其他页可能仍在做大幅位置调整，或刚恢复了上一轮对象。只在未改动标签上
    # 做试排，合并时保留同一候选里已经存在的修改，不能覆盖整份文稿。
    target = Presentation(next_file) if next_file.is_file() else source
    stable = {}
    unit = source.slide_width/WIDTH
    groups = label_groups(pages)
    pending = defaultdict(dict)
    for (page,shape),items in groups.items():
        if (page,shape) in attempted and (page,shape) not in changed:
            # 短英文、数字第二批有新的整像素落点和反向字距方案，第一批无收益时仍可验证。
            if (len(items)!=1 or not re.fullmatch(r'[!-~−][ -~−]{0,31}',items[0].get('sourceText',''))
                    or 'sourceBaseline' not in items[0]):
                continue
        if all(r['passed'] for r in items) or any(
                r.get('manualReview') or r.get('error') is None or
                (r.get('evidence')!='matched' and not r.get('spacingOverflow') and not axis_gap_probe(r)) for r in items):
            continue
        # 两个标签区域重叠时，无法归因于某一个对象。保留失败证据交给人工处理。
        if any(other!=shape and p==page and overlap(items[0]['box'],rows[0]['box'])
               for (p,other),rows in groups.items()):
            continue
        if target is not source:
            if page not in stable:
                old = {q.shape_id:q._element.xml for q in source.slides[page].shapes}
                stable[page] = {q.shape_id for q in target.slides[page].shapes
                                if q._element.xml==old.get(q.shape_id)}
            if shape not in stable[page]:
                continue
        pending[page][shape] = items
    if not pending:
        return {}
    deck = Presentation()
    deck.slide_width,deck.slide_height = source.slide_width,source.slide_height
    trials = []
    budget = 60000
    symbols = None
    if attempted and os.environ.get('DRAWIO_NATIVE_SYMBOLS')=='1':
        from pptx_symbols import Budget
        symbols = Budget()
    for order,(page,targets) in enumerate(pending.items()):
        slide = source.slides[page]
        objects = {q.shape_id:q for q in slide.shapes}
        labels = {k['shape']:k for k in manifest[page]['labels']}
        plans, glyphs = {}, {}
        if ppt.with_suffix('.pdf').is_file() and any('pdfBaseline' in items[0] for items in targets.values()):
            with fitz.open(ppt.with_suffix('.pdf')) as original:
                image = original[page]
                if any((page,sid) not in attempted and items[0].get('spacingOverflow')
                       for sid,items in targets.items()):
                    sites = text_sites(manifest[page]['labels'],slide,image,unit,(WIDTH,HEIGHT))
                    glyphs = {r['shape']:r['_glyphBoxes'] for r in sites if r.get('_glyphBoxes')}
                scale = WIDTH/image.rect.width
                pix = image.get_pixmap(matrix=fitz.Matrix(scale,scale))
                actual = Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))
            reference = reference_frame(refs[page],manifest[page]['aspect'])
            for sid,items in targets.items():
                if (page,sid) in attempted:
                    plans[sid] = list(trial_retrack(reference,actual,objects[sid],items,labels.get(sid),unit))
                row = items[0]
                row['inkMotion'] = ink_motion(reference,actual,row['box'],row.get('baselineAxis')=='x')
        choices = {sid:plans.get(sid,[])+list(options(objects[sid],items,unit,(page,sid) in attempted,source=labels.get(sid)))
                   for sid,items in targets.items()}
        for sid,values in choices.items():
            if (page,sid) not in attempted:
                values[:0] = list(fit_edges(values,objects[sid],targets[sid],glyphs.get(sid),unit))
            elif (symbols and all(t.get('evidence')=='matched' and 'runIndex' not in t
                                  for t in targets[sid])):
                # 只有第二批才允许自然回退。仍先验累计字号，后按同一预算裁剪候选。
                values[24:24] = symbols.trials(labels.get(sid),objects[sid],manifest[page]['aspect'],
                                               refs[page],unit)
        choices = {sid:list(size_limited(objects[sid],labels.get(sid),values))
                   for sid,values in choices.items()}
        # 控制一次性临时文件的页数与图元数。超过预算的标签继续保持未过线，
        # 不删除检查项，也不会因为试排成本高而降低验收要求。
        remaining = len(pending)-order
        count = min(max(map(len,choices.values())),48,(240-len(trials)+remaining-1)//remaining,
                    budget//len(objects))
        for sid,values in choices.items():
            if (page,sid) in attempted:
                choices[sid] = reserve_han(objects[sid],targets[sid],labels.get(sid),values,count)
        for idx in range(count):
            changes = {sid:values[idx] for sid,values in choices.items() if idx<len(values)}
            copy = deck.slides.add_slide(deck.slide_layouts[6])
            for sid,q in objects.items():
                copy.shapes._spTree.insert_element_before(deepcopy(q._element),'p:extLst')
                if sid in changes:
                    apply_edit(copy.shapes[-1],changes[sid],unit)
            trials.append((page,changes))
            budget -= len(objects)
    tested = sorted({(page+1,sid) for page,changes in trials for sid in changes})
    report = dict(slides=len(trials),attempted=[dict(slide=p,shape=s) for p,s in tested],chosen=[])
    if not trials:
        report['reason'] = 'Probe deck budget exceeded'
        return report
    sample = Path(next_file).with_suffix('.probes.pptx')
    deck.save(sample)
    render(sample)
    winners = {}
    with fitz.open(sample.with_suffix('.pdf')) as doc:
        font_cache = {}
        if len(doc)!=len(trials):
            raise ValueError('Incomplete native typography probe PDF')
        last = None
        for index,(page,changes) in enumerate(trials):
            if page!=last:
                ref = reference_frame(refs[page],manifest[page]['aspect'])
                last = page
            actual = doc[index]
            scale = WIDTH/actual.rect.width
            pix = actual.get_pixmap(matrix=fitz.Matrix(scale,scale))
            rendered = Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))
            # 原生试排必须保留阅读方向、字序与脚标，超框候选不可凭像素分数抢占名额。
            unsafe = set()
            native = []
            if any('pdfBaseline' in pending[page][sid][0] for sid in changes):
                entries = manifest[page]['labels']
                native = text_sites(entries,deck.slides[index],actual,unit,(WIDTH,HEIGHT),
                                    verify_named=office_verifier(actual,entries,cache=font_cache))
                unsafe = {r['shape'] for r in native if r.get('failure') or r.get('manualReview')}
            for sid,choice in changes.items():
                if sid in unsafe:
                    continue
                items = pending[page][sid]
                base = [r['error'] for r in items]
                values = [active_error(ref,rendered,r['box']) for r in items]
                if not dominance(base,values) or values==base:
                    continue
                # 文字贴近坐标轴时，端点框可能同时覆盖笔画。禁止以丢掉一个已过线
                # 端点或折角为代价改字。整套重导后仍按原始固定框逐处重新验收。
                neighbors = [r for r in pages[page]['checks']
                             if 'label' not in r and r['kind']!='page' and overlap(items[0]['box'],r['box'])]
                near = [active_error(ref,rendered,r['box']) for r in neighbors]
                if any(v is None or (r['passed'] and v>r['limit']) for v,r in zip(near,neighbors)):
                    continue
                rank = (sum(v>r['limit'] for v,r in zip(values,items)),
                        sum(v>r['limit'] for v,r in zip(near,neighbors)),max(values),sum(values))
                key = (page,sid)
                if key not in winners or rank<winners[key][0]:
                    # 只有几何与像素都合格且有望成为优选的试排，才解析内嵌字体。
                    if 'naturalSymbol' in choice:
                        from pptx_symbols import inspect_symbol
                        site = next((t for t in native if t['shape']==sid and t['kind']=='text'),{})
                        result = inspect_symbol(actual,site,choice['naturalSymbol'])
                        if not result['passed']:
                            continue
                        choice['naturalSymbol']['probeOrigin'] = result['origin']
                    winners[key] = (rank,choice,base,values)
    for (page,sid),(_,choice,base,values) in winners.items():
        q = next(s for s in target.slides[page].shapes if s.shape_id==sid)
        apply_edit(q,choice,unit)
        report['chosen'].append(dict(slide=page+1,shape=sid,edit=choice,before=base,probe=values))
    if winners:
        target.save(next_file)
    return report
