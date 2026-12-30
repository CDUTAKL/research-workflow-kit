"""Optional preflight on native solid connectors, before the typography freeze."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from lxml import etree as ET
import pymupdf as fitz
from PIL import Image
from pptx import Presentation

from pptx_checks import (WIDTH, HEIGHT, active_error, inspect_frame, reference_frame,
                         require_unique_ids)
from pptx_labels import text_sites
from pptx_refine import overlap


# LibreOffice 内部一百分之一毫米约等于本画布的 0.057 像素。按这个量级
# 分别试探位置和宽度。每条线只沿法向变动，宽度最多变化原值的 5%。
STEP = 360
OPTIONS = ((1,0),(2,0),(0,-2),(1,-2),(2,2),(3,2),(1,-3),(0,-3),
           (2,-3),(3,0),(0,2),(-1,0),(1,2),(2,-2),(0,-1),(0,1),
           (-2,0),(-1,-2),(-1,2),(3,-1),(2,1),(1,-1),(1,1),(2,-1))
PAGE_LIMIT, OBJECT_LIMIT = 240, 60000


def _actual(page):
    if abs(page.rect.width/page.rect.height-WIDTH/HEIGHT)>=.001:
        raise ValueError('Expected a 16:9 stroke probe')
    scale = WIDTH/page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale))
    return Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((WIDTH,HEIGHT))


def _checks(slide, page, entry, unit):
    """使用原始清单构造整页、曲线、文字、折角和端点框。坐标不从候选反推。"""
    ref = entry['reference']
    image = reference_frame(ref,entry['aspect'])
    text = text_sites(entry['labels'],slide,page,unit,(WIDTH,HEIGHT))
    return inspect_frame(image,_actual(page),ref,entry['endpoints'],unit,
                         wires=entry['wires'],curves=entry['curves'],text=text)['checks']


def _points(q):
    return ((q.begin_x,q.begin_y),(q.end_x,q.end_y))


def _solid(q):
    # 已有原生箭头、显式连接关系、旋转、虚线等由原导出器负责。
    return (not q.rotation and q._element.xpath('./p:spPr/a:ln/a:solidFill')
            and not q._element.xpath('./p:spPr/a:ln/*[not(self::a:solidFill)]'
                                      '|./p:nvCxnSpPr/p:cNvCxnSpPr/*'))


def _plans(slide, entry, rows, unit):
    """只给源图上已有且能逐一对应的线段提出候选。同一位置有多条线时不猜。"""
    # 页面未合格且多个内部采样点连续偏差明显时，也检查较长的阶梯线。
    # 已通过整页及已清晰的短线不参与。旧坐标框、阈值和通过状态不变。
    check_long = any(r['kind']=='page' and not r['passed'] for r in rows)
    if (not PAGE_LIMIT or len(slide.shapes)>OBJECT_LIMIT or
            not any(not r['passed'] and ('line' in r or 'directions' in r) for r in rows)):
        return
    lines = [q for q in slide.shapes if q._element.tag.endswith('}cxnSp')]
    native,source = defaultdict(list),defaultdict(list)
    for q in lines:
        native[_points(q)].append(q)
    for wire in entry['wires']:
        for seg in wire['segments']:
            source[tuple(map(tuple,seg))].append(wire)
    eligible = {}
    for seg,matches in native.items():
        if len(matches)!=1 or len(source[seg])!=1 or seg[::-1] in native:
            continue
        q,wire = matches[0],source[seg][0]
        if not wire['marked'] and _solid(q) and (q.width==0) != (q.height==0):
            eligible[q.shape_id] = wire['id']
    for q in lines:
        sid = q.shape_id
        if sid not in eligible or not q.line.width:
            continue
        w = q.line.width
        # 法向微移只能补偿抗锯齿和量化。退化的短段、极细线和粗色块保持原状。
        if not 1 <= w/unit <= 8 or max(q.width,q.height)<2*w:
            continue
        axis = int(q.height==0)
        start,end = _points(q)
        k = start[axis]
        lo,hi = sorted([start[1-axis],end[1-axis]])
        pad = 3+w/(2*unit)
        rect = [q.left/unit-pad,q.top/unit-pad,
                (q.left+q.width)/unit+pad,(q.top+q.height)/unit+pad]
        sites = {r['id']:r for r in rows if r['kind']!='page' and overlap(r['box'],rect)}
        required = any(not r['passed'] and ('line' in r or 'directions' in r) for r in sites.values())
        inspect_long = (check_long and not required and len(source[_points(q)][0]['segments'])>=3 and
                        sum(r['kind']=='interior' and r.get('error') is not None and
                            r['error']>.5*r['limit'] for r in sites.values())>=3)
        if not required and not inspect_long:
            continue
        # 空白框既没有线位依据，也不可能通过逐框不退化约束，不浪费临时页。
        if any(r.get('error',0) is None for r in sites.values()):
            continue
        fixed = False
        neighbors = []
        # 保留 T 形分叉与折角的接触关系。遇到箭头、斜线或另一段共线的
        # 延长线时，不允许移动中心，只尝试笔宽。不同线的内部交叉不建节点。
        for other in lines:
            if other.shape_id==sid:
                continue
            a,b = _points(other)
            if other.width and other.height:
                # 线端落在斜线中途时，仅移动正交线会把接点拉开。按源 EMU
                # 判共线，禁止将相近但不相交的点按显示像素取整后强行吸附。
                for x,y in (start,end):
                    if (min(a[0],b[0])<=x<=max(a[0],b[0]) and
                            (x-a[0])*(b[1]-a[1])==(y-a[1])*(b[0]-a[0])):
                        fixed = True
            for index,p in enumerate((a,b)):
                if not lo<=p[1-axis]<=hi or abs(p[axis]-k)>6*STEP:
                    continue
                if (p[axis]!=k or other.shape_id not in eligible
                        or (other.width==0)==(q.width==0) or max(other.width,other.height)<=6*STEP):
                    fixed = True
                else:
                    neighbors.append((other.shape_id,index))
        for curve in entry.get('curves',()):
            if any(p[axis]==k and lo<=p[1-axis]<=hi for part in curve['parts'] for p in part):
                fixed = True
        # 仅匹配导出器生成且同属这条线的直角补片。普通矩形不参与修改。
        joints = [j.shape_id for j in slide.shapes
                  if j.name==eligible[sid]+'-miter' and j.width==j.height==w
                  and (j.left+w//2,j.top+w//2) in (start,end)]
        choices = [(d,b) for d,b in OPTIONS if (not fixed or d==0)
                   and abs(b)*STEP<=.05*w and abs(d)*STEP<=.1*w
                   and w/2+4*STEP<k<(WIDTH,HEIGHT)[axis]*unit-w/2-4*STEP]
        if choices:
            yield dict(shape=sid,line=eligible[sid],axis=axis,sites=sites,refineInterior=inspect_long,
                       neighbors=neighbors,joints=joints,choices=choices)


def _apply(objects, plan, choice):
    """只写原生线的位置和宽度，以及相接线末端和直角补片。图层和编号不变。"""
    if choice not in plan['choices']:
        raise ValueError('Unexpected stroke adjustment')
    d,b = (n*STEP for n in choice)
    axis = plan['axis']
    offset,extent = (('left','width'),('top','height'))[axis]
    q = objects[plan['shape']]
    if d:
        setattr(q,offset,getattr(q,offset)+d)
        for sid,side in plan['neighbors']:
            node = objects[sid]
            attr = ('begin_','end_')[side]+('x','y')[axis]
            setattr(node,attr,getattr(node,attr)+d)
    if b:
        q.line.width += b
    for sid in plan['joints']:
        joint = objects[sid]
        setattr(joint,offset,getattr(joint,offset)+d-b//2)
        setattr(joint,extent,getattr(joint,extent)+b)


def _batches(plans):
    """同页可并行试排互不影响的对象。共用检测框的对象分批，避免把收益归错线。"""
    batches = []
    for plan in plans:
        for used,group in batches:
            if used.isdisjoint(plan['sites']):
                used.update(plan['sites'])
                group.append(plan)
                break
        else:
            batches.append((set(plan['sites']),[plan]))
    return [group for _,group in batches]


def _score(reference,actual,plan):
    # 每个受影响的原框必须持平或改善。不能用长线的多个检查点抵消短刻度的退化。
    errors = []
    improved = False
    for row in plan['sites'].values():
        value = active_error(reference,actual,row['box'])
        if row['error'] is None or value is None or value>row['error']:
            return None
        if (not row['passed'] or (plan.get('refineInterior') and row['kind']=='interior')) and (
                'line' in row or 'directions' in row) and value<row['error']:
            improved = True
        errors.append((value,row['limit']))
    if improved:
        return (sum(e>t for e,t in errors),max(e for e,_ in errors),sum(e for e,_ in errors))


def _probe(source, groups, manifest, path, render, report):
    """试排页数、对象数有硬上限。无预算、无收益或局部冲突均维持初稿。"""
    deck = Presentation()
    deck.slide_width,deck.slide_height = source.slide_width,source.slide_height
    trials = []
    remaining = OBJECT_LIMIT
    for n,(index,plans) in enumerate(groups):
        slide = source.slides[index]
        count = min(8 if plans[0]['refineInterior'] else PAGE_LIMIT,
                    max(len(p['choices']) for p in plans),
                    (PAGE_LIMIT-len(trials)+len(groups)-n-1)//(len(groups)-n),
                    remaining//len(slide.shapes))
        for order in range(count):
            new = deck.slides.add_slide(deck.slide_layouts[6])
            for q in slide.shapes:
                new.shapes._spTree.insert_element_before(deepcopy(q._element),'p:extLst')
            objects = {q.shape_id:q for q in new.shapes}
            choices = [(p,p['choices'][order]) for p in plans if order<len(p['choices'])]
            for plan,choice in choices:
                _apply(objects,plan,choice)
            trials.append((index,choices))
            remaining -= len(objects)
    report.update(slides=len(trials),objects=OBJECT_LIMIT-remaining)
    if not trials:
        return {}
    deck.save(path)
    render(path)
    winners = {}
    with fitz.open(path.with_suffix('.pdf')) as pdf:
        if len(pdf)!=len(trials):
            raise ValueError('Incomplete native stroke probe PDF')
        last = None
        for trial,(index,choices) in enumerate(trials):
            if index!=last:
                entry = manifest[index]
                ref = reference_frame(entry['reference'],entry['aspect'])
                last = index
            actual = _actual(pdf[trial])
            for plan,choice in choices:
                score = _score(ref,actual,plan)
                key = index,plan['shape']
                if score is not None and (key not in winners or score<winners[key][0]):
                    winners[key] = score,plan,choice,trial+1,{
                        k:active_error(ref,actual,r['box']) for k,r in plan['sites'].items()}
    return winners


def _diff(old,new):
    """只承认几何五项。把获准属性临时还原后再比对整棵 XML，拒绝改色、换箭头等。"""
    changes = {}
    check = deepcopy(new._element)
    for name,attrs in (('xfrm/a:off',('x','y')),('xfrm/a:ext',('cx','cy')),('ln',('w',))):
        path = './p:spPr/a:'+name
        before,after = old._element.xpath(path),check.xpath(path)
        if len(before)!=1 or len(after)!=1:
            continue
        for attr in attrs:
            x,y = before[0].get(attr),after[0].get(attr)
            if x is not None and y is not None and x!=y:
                changes[attr] = dict(before=int(x),after=int(y),delta=int(y)-int(x))
                after[0].set(attr,x)
    def normalize(node):
        return ET.tostring(node,method='c14n',exclusive=True)
    if not changes or normalize(old._element)!=normalize(check):
        raise ValueError('Unapproved stroke XML change')
    return changes


def _audit(source,target,manifest,allowed):
    if len(source.slides)!=len(target.slides) or len(source.slides)!=len(manifest):
        raise ValueError('Stroke candidate changed slide count')
    changes = []
    for i,(left,right) in enumerate(zip(source.slides,target.slides)):
        labels = {r['shape'] for r in manifest[i]['labels']}
        require_unique_ids(right,i+1)
        for a,b in zip(left.shapes,right.shapes,strict=True):
            if ((a.shape_id,a._element.tag,getattr(a,'text','')) !=
                    (b.shape_id,b._element.tag,getattr(b,'text',''))):
                raise ValueError('Stroke candidate changed IDs, layer order or native text')
            if a.shape_id not in labels and a._element.xml!=b._element.xml:
                if (i,a.shape_id) not in allowed:
                    raise ValueError('Unexpected non-text change before stroke calibration')
                changes.append(dict(slide=i+1,shape=a.shape_id,propertiesEmu=_diff(a,b)))
    return changes


def stroke_regressions(before, after, probe=None):
    """比较两次正式验收的原框。传入试排记录时检查受影响区域，同时保护所有已过框。"""
    if len(before)!=len(after):
        raise ValueError('Stroke verification changed page count')
    affected = defaultdict(set)
    if probe is not None:
        for row in probe['chosen']:
            for key in row['regions']:
                affected[row['slide'],key].add(row['shape'])
    problems = []
    for index,(old,new) in enumerate(zip(before,after),1):
        if old.get('slide',index)!=index or new.get('slide',index)!=index:
            raise ValueError('Stroke verification changed page order')
        for a,b in zip(old['checks'],new['checks'],strict=True):
            if any(a.get(k)!=b.get(k) for k in ('id','kind','box','limit','line','shape','label')):
                raise ValueError('Stroke verification changed source checks')
            owners = affected[index,a['id']]
            lost = a['passed'] and not b['passed']
            # 文字粗排可能同时改善或改变与端点无关的字框。对独立文字轮次的
            # 误差由原文字回退器判断。本工具始终保护已过框和线条影响的全部框。
            guarded = probe is None or owners or 'directions' in a or 'line' in a or a['kind']=='page'
            worse = (a['error'] is not None and (b['error'] is None or b['error']>a['error']))
            evidence_lost = (a.get('evidence','matched')=='matched'
                             and b.get('evidence','matched')!='matched')
            if lost or (guarded and (worse or evidence_lost)):
                problems.append(dict(slide=index,id=a['id'],kind=a['kind'],shapes=sorted(owners),
                                     before=a['error'],after=b['error'],lost=lost))
    return problems


def calibrate(ppt, manifest, render, next_file, *, pages=None):
    """基于已正式验收的首轮试排。仅写临时探测页和下一轮工作稿，绝不替换首轮。"""
    ppt,next_file = Path(ppt),Path(next_file)
    sample = next_file.with_suffix('.probes.pptx')
    if (ppt.resolve() in (next_file.resolve(),sample.resolve())
            or next_file.exists() and next_file.samefile(ppt)):
        raise ValueError('Keep stroke baseline and candidate separate')
    if sample.exists() or sample.with_suffix('.pdf').exists():
        raise FileExistsError('Stroke trial must use a fresh probe file')
    source = Presentation(ppt)
    if len(source.slides)!=len(manifest) or (pages is not None and len(pages)!=len(manifest)):
        raise ValueError('Incomplete native stroke baseline')
    unit = source.slide_width/WIDTH
    report = dict(kind='strokes',baseline=ppt.name,slides=0,objects=0,
                  attempted=[],strokeTargets=[],chosen=[],strokeChanges=[])
    if pages is None:
        with fitz.open(ppt.with_suffix('.pdf')) as pdf:
            if len(pdf)!=len(manifest):
                raise ValueError('Incomplete native stroke baseline PDF')
            pages = [dict(checks=_checks(slide,pdf[i],manifest[i],unit))
                     for i,slide in enumerate(source.slides)]
    groups = []
    for index,(slide,entry,page) in enumerate(zip(source.slides,manifest,pages)):
        if (page.get('slide',index+1)!=index+1 or page.get('source',entry['source'])!=entry['source']):
            raise ValueError('Stroke baseline page order mismatch')
        if not entry['wires'] or entry.get('fontWarnings'):
            continue
        require_unique_ids(slide,index+1)
        plans = list(_plans(slide,entry,page['checks'],unit))
        groups.extend((index,g) for g in _batches([p for p in plans if not p['refineInterior']]))
        groups.extend((index,g) for g in _batches([p for p in plans if p['refineInterior']]))
        report['strokeTargets'].extend(dict(slide=index+1,shape=p['shape']) for p in plans)
    if not groups:
        return report
    # 下一轮可含主循环已提出的文字粗调，但任何预先发生的线条变化都不允许。
    target = Presentation(next_file if next_file.is_file() else ppt)
    _audit(source,target,manifest,set())
    groups.sort(key=lambda pair:pair[1][0]['refineInterior'])
    winners = _probe(source,groups,manifest,sample,render,report)
    if not winners:
        return report
    allowed = set()
    for (index,sid),(_,plan,choice,trial,values) in winners.items():
        objects = {q.shape_id:q for q in target.slides[index].shapes}
        _apply(objects,plan,choice)
        allowed.update((index,key) for key in
                       [sid,*plan['joints'],*(s for s,_ in plan['neighbors'])])
        report['chosen'].append(dict(slide=index+1,shape=sid,line=plan['line'],
            refineInterior=plan['refineInterior'],axis='xy'[plan['axis']],moveEmu=choice[0]*STEP,widthEmu=choice[1]*STEP,trial=trial,
            regions={k:dict(before=row['error'],probe=values[k]) for k,row in plan['sites'].items()}))
    report['strokeChanges'] = _audit(source,target,manifest,allowed)
    target.save(next_file)
    return report
