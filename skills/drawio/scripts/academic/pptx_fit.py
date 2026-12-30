"""Use the source type, measured PDF baseline and raster ink only to propose native edits."""
from itertools import chain
import math
import re
import numpy as np
from pptx_mixed import font_tracking, mixed_choices
from pptx_labels import CJK


def tone_axis(image,box,axis):
    """沿字行积分墨量。背景从边框估算，不假定文字一定是黑字白底。"""
    crop = np.asarray(image.crop(box),dtype=np.float32)
    bg = np.median(np.concatenate((crop[0],crop[-1],crop[:,0],crop[:,-1])),axis=0)
    ink = np.maximum(0,abs(crop-bg).mean(2)-3)
    projection = ink.sum(axis=axis)
    if projection.size<3 or projection.sum()<1:
        return None
    cdf = (np.cumsum(projection)-projection*.5)/projection.sum()
    return np.interp(np.linspace(.07,.93,45),cdf,np.arange(len(cdf)))


def ink_motion(reference,actual,box,vertical=False):
    """取投影分位数位移的中位数，少量异常笔画不应牵动整行。亚像素估计只生成候选。"""
    axis = int(vertical)
    a,b = (tone_axis(im,box,axis) for im in (reference,actual))
    if a is None or b is None:
        return 0.
    shift = float(np.median(a-b))
    return round(shift,3) if abs(shift)<=1 else 0.


def uniform_tracking(run,unit):
    factor = font_tracking(run['family'],run.get('sourceSize'),run['bold'],run['italic'])
    if not factor:
        return 0.
    step = factor*run['size']/unit
    return step if abs(step)<=2 else 0.


def measured_mixed(shape,row,unit,base):
    """补充至多九个水平混排候选。base 来自同一标签测得的字距和基线修正。"""
    if (shape.rotation or row.get('passed') or row.get('manualReview')
            or ((row.get('failure') or row.get('evidence')!='matched') and not row.get('spacingOverflow'))
            or not row.get('mixedSpacing') or not row.get('pdfBox')
            or 'sourceBaseline' not in row or 'pdfBaseline' not in row
            or row.get('sourceText')!=shape.text or base.get('tracking',0)<=0):
        return
    runs = shape.text_frame.paragraphs[0].runs
    if len(runs)!=1 or not runs[0].font.size:
        return
    size = runs[0].font.size
    em = size/unit
    extra = sum(g['excessPx'] for g in row['mixedSpacing'])
    # 将原生字距从百分之一磅换算到像素。若校正本身还会增加行宽，
    # 交给既有的首尾位置检查和单位词组试排，避免挤压末尾标点。
    if not 12<=em<=100 or len(shape.text)*base['tracking']*127/unit>extra:
        return
    length = row['pdfBox'][2]-row['pdfBox'][0]-extra
    baseline = row['sourceBaseline']
    delta = round(baseline)-baseline
    # 本机实测字号台阶约 0.1 磅，即 1270 EMU。不到半档则沿用原有试排。
    if abs(delta)<635/unit or length<=0:
        return
    quantum = math.copysign(1270/size,delta)
    center = (shape.top+shape.height/2)/unit
    estimate = max(-.005,min(.005,delta/em))
    gaps = base['gaps']
    for ratio,step in ((estimate,.18),(quantum,.18),(2*quantum,.375)):
        if abs(ratio)>.012:
            continue
        # 按净行宽反向校正统一字距。“字符加空格”段需要同时计入两份字距。
        shrink = round(ratio*length*unit/127/(len(shape.text)-1+len(gaps)))
        for side in (0,-step,step):
            yield dict(dx=base['dx']+side,dy=base['dy']+ratio*(center-row['pdfBaseline']),
                       tracking=base['tracking']-shrink,gaps={k:v-shrink for k,v in gaps.items()},
                       sizePercent=ratio*100)


def trial_options(shape,items,unit,source,second=False):
    """优先校准 PDF 实际基线和字体支持的字距。保守试探相邻的排版量化档位。"""
    row = items[0]
    if 'pdfBaseline' not in row or not source or 'runs' not in source:
        return
    start = source['runs'][0]
    runs = shape.text_frame.paragraphs[0].runs
    angle = int(shape.rotation)
    if angle not in (0,90,270) or shape.rotation!=angle:
        return
    direction = {0:0,90:1,270:-1}[angle]
    shift = row['baselineCorrection']
    em = start['size']/unit
    if abs(shift)>min(8,.32*em):
        return
    def pos(along,normal,**extra):
        x,y = (normal,along*direction) if direction else (along,normal)
        return dict(dx=round(x,4),dy=round(y,4),**extra)
    # 当前只有一个原生文本段可按原空格拆分。二轮已拆过的对象不能再次切分。
    plans = list(mixed_choices(shape,items,unit,start))
    if plans:
        normal = 'dx' if direction else 'dy'
        for choice in plans:
            yield choice
            if abs(choice[normal]-plans[0][normal])<.1:
                for offset in (.48,-.35):
                    yield dict(choice,sizePercent=offset)
        if not second and len(source['runs'])==1:
            yield from measured_mixed(shape,row,unit,plans[0])
        return
    if row.get('spacingOverflow'):
        return
    measured = row.get('inkMotion',0.)*(direction or 1)
    if len(items)>1:
        # 只移动正文位置时脚标应同步移动。实测脚标偏差另用原生基线微调，
        # 只校正最需要帮助的一项，其余脚标必须在同轮不变或改善。
        for part in items[1:]:
            if not part['passed']:
                for sz in (-.5,.5,-.25,.25):
                    for dy in (0,-.5,.5):
                        yield pos(0,dy,sizePercent=sz,run=part['runIndex'])
        for dy in (0,-.24,.24,-.48,.48):
            for dx in (0,measured,-.2,.2):
                yield pos(dx,shift+dy)
        for part in items[1:]:
            i = part['runIndex']
            base = int(runs[i]._r.rPr.get('baseline','0'))
            for step in (-1000,1000):
                change = base+step
                if base*change>0:
                    for dx in (0,-.22,.22):
                        yield pos(dx,shift,run=i,baseline=change)
        return
    if (second and len(runs)==1 and len(source['runs'])==1 and not start.get('shift')
            and runs[0].font.size and 12<=em<=100 and 'sourceBaseline' in row
            and re.fullmatch(r'[!-~−][ -~−]{0,31}',shape.text) and shape.text==shape.text.strip()):
        # 正交轴名和短西文在最终栅格上可能沿法向取整。先保留原来的字号和居中
        # 微调，再按原基线两侧的整数落点试排。所有候选仍使用同一字族、颜色与字重。
        for sz in (0,.35,-.35,.7,-.7):
            for dx in (0,measured,-.375,.375):
                yield pos(dx,shift,sizePercent=sz)
        baseline = row['sourceBaseline']
        sign = -direction if direction else 1
        current = runs[0].font.size/unit
        # 拉丁大写和数字的墨高约为 0.7 em。按基线误差估计所需字高，再以平均
        # 字宽补回行长。只将这些近似值用作候选，最终逐一渲染，不能据此判合格。
        for bias in (0,-.28,.28,-.55,.55):
            for edge in sorted({math.floor(baseline),math.ceil(baseline)},key=lambda n:abs(n-baseline)):
                delta = edge-baseline
                if abs(delta)>.88:
                    continue
                desired = max(-.0145,min(.0145,sign*delta/(.7*em)))
                size = em*(1+max(-.018,min(.018,desired+bias/100)))
                if abs(size-current)>.03*current:
                    continue
                extra = {} if len(shape.text)==1 else {'tracking':round((current-size)*.55*unit/127)}
                for side in (0,-.16,.16):
                    yield pos(measured+side,shift+delta-sign*.37*(size-current),
                              sizePercent=round((size/current-1)*100,4),**extra)
        return
    if len(runs)>1 or second:
        # 不再加字距，只在同样的原生段上微调。
        for sz in (0,.35,-.35,.7,-.7):
            for dx in (0,measured,-.375,.375):
                for dy in (0,-.5,.5):
                    yield pos(dx,shift+dy,sizePercent=sz)
        return
    if CJK.search(shape.text):
        advance = uniform_tracking(start,unit)
        if not advance:
            return
        origin = -advance*{'start':0,'middle':.5,'end':1}[source['align']]
        # 仅等宽汉字可以用 em 作字宽。控制全行字距并保持字心间隔时，
        # 小幅改变字号可独立校正字高，避免基线取整让字的上下边缘同时偏移。
        if all(CJK.fullmatch(c) for c in shape.text) and len(shape.text)>=2:
            for sz in (-1.1,1.1,-1.3,1.3,-.9,.9):
                step = (advance-em*sz*.01)
                if abs(step)>min(2.,em*.04):
                    continue
                for d in (0,.06,-.06):
                    yield pos(origin,shift+math.copysign(.35,sz),sizePercent=sz,
                              tracking=round((step+d)*unit/127))
        for side,extra in ((0,0),(-.24,0),(.24,0),(0,-.45),(0,.45)):
            for delta,sz in ((0,0),(0,-.35),(-.16,.7),(.16,-.7),(-.08,.35),(.08,-.35),
                             (0,.35),(-.16,0),(.16,0)):
                yield pos(origin+side,shift+extra,sizePercent=sz,
                          tracking=round((advance+delta)*unit/127))
        return
    # 西文字母和数字不要套用汉字间距。沿行方向瞄准实测笔画偏差，
    # 法向使用 PDF 文字基线，用少量相邻候选处理像素落点。
    for dx,dy in ((-.5,0),(.5,0),(0,-.5),(0,.5),(-.25,0),(.25,0),(0,-1),(0,1)):
        yield dict(dx=dx,dy=dy)
    for sz in (-.25,.25,-.5,.5):
        yield dict(sizePercent=sz)
    for side in (.25,-.25):
        for sz in (.35,-.35):
            for density in (.08,.16):
                tracking = -math.copysign(density,sz)
                yield pos(side,shift,sizePercent=sz,tracking=round(tracking*unit/127))
    for dy in (0,-.4,.4):
        for dx in (0,measured,-.25,.25,-.5,.5):
            for sz in (0,-.35,.35,.7,-.7):
                extra = {}
                if len(shape.text)>1 and not direction and sz:
                    extra['tracking'] = round(-sz*em*.005*unit/127)
                yield pos(dx,shift+dy,sizePercent=sz,**extra)


def candidates(original, guided):
    """按稳定顺序去重，优先使用实测建议，仍有试排名额时再尝试通用方案。"""
    seen = set()
    for choice in chain(guided,original):
        key = str(sorted(choice.items()))
        if key not in seen:
            seen.add(key)
            yield choice
