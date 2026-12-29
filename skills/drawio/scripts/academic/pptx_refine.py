"""Try bounded native text edits on temporary slides and re-render the winning deck."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

import pymupdf as fitz
from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn

from pptx_checks import active_error, reference_frame, WIDTH, HEIGHT
from pptx_labels import CJK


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


def options(shape,items,unit,second=False):
    """只改变可编辑属性。候选范围与源字号、PDF 实测基线和空格有关，与样本内容无关。"""
    title = items[0]
    runs = shape.text_frame.paragraphs[0].runs
    gaps = title.get('mixedSpacing',())
    if second:
        # 仅在上一批已经改善、但整套重导后仍未过线的对象上缩小搜索步长。
        # 对于原封未动的对象重复同一批探针没有任何信息增益。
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
    if shape.text!=before:
        raise ValueError('Typography probe changed native characters')


def overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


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
            continue
        if all(r['passed'] for r in items) or any(
                r.get('manualReview') or r.get('error') is None or
                (r.get('evidence')!='matched' and not r.get('spacingOverflow')) for r in items):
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
    for order,(page,targets) in enumerate(pending.items()):
        slide = source.slides[page]
        objects = {q.shape_id:q for q in slide.shapes}
        choices = {sid:list(options(objects[sid],items,unit,(page,sid) in attempted))
                   for sid,items in targets.items()}
        # 控制一次性临时文件的页数与图元数。超过预算的标签继续保持未过线，
        # 不删除检查项，也不会因为试排成本高而降低验收要求。
        remaining = len(pending)-order
        count = min(max(map(len,choices.values())),48,(240-len(trials)+remaining-1)//remaining,
                    budget//len(objects))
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
            for sid,choice in changes.items():
                items = pending[page][sid]
                base = [r['error'] for r in items]
                values = [active_error(ref,rendered,r['box']) for r in items]
                if not dominance(base,values) or values==base:
                    continue
                rank = (sum(v>r['limit'] for v,r in zip(values,items)),max(values),sum(values))
                key = (page,sid)
                if key not in winners or rank<winners[key][0]:
                    winners[key] = (rank,choice,base,values)
    for (page,sid),(_,choice,base,values) in winners.items():
        q = next(s for s in target.slides[page].shapes if s.shape_id==sid)
        apply_edit(q,choice,unit)
        report['chosen'].append(dict(slide=page+1,shape=sid,edit=choice,before=base,probe=values))
    if winners:
        target.save(next_file)
    return report
