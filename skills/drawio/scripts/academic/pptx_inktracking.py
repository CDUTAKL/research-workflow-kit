"""Propose native spacing within an existing mixed label, without changing review or scoring."""
from copy import deepcopy
import re
import numpy as np
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx_labels import CJK


def line_motion(reference, actual, row, angle, em):
    """沿阅读方向拟合整行平移与总伸缩。采样不改原图和判定框。"""
    left,top,right,bottom = row['box']
    rect = row['pdfBox']
    lo,hi = ((rect[0]-left,rect[2]-left) if angle==0 else
             (rect[1]-top,rect[3]-top) if angle==90 else (bottom-rect[3],bottom-rect[1]))
    if hi-lo < em:
        return
    a,b = (np.rot90(np.asarray(im.crop(row['box']),dtype=np.float32).mean(2),int(angle//90))
           for im in (reference,actual))
    margin = min(4,int(.1*em))
    n = a.shape[1]-2*margin
    if margin<2 or n<em:
        return
    # 以移动后的参考笔画和实际笔画的距离估计小范围位移。每个窗口只提供
    # 一个测量值，只拟合整行或词组的墨量位置，不逐字移动。
    estimates = []
    for idx in np.array_split(np.arange(margin,n+margin),max(2,min(24,round(1.3*n/em)))):
        seg = b[:,idx]
        if seg.std()<6:
            continue
        loss = [float(np.mean((a[:,idx+dx]-seg)**2)) for dx in range(-margin,margin+1)]
        k = int(np.argmin(loss))
        if not 0<k<len(loss)-1:
            continue
        l,c,r = loss[k-1:k+2]
        bend = l+r-2*c
        if bend>1:
            estimates.append(((idx.mean()+.5-lo)/(hi-lo),k-margin+(l-r)/(2*bend)))
    if len(estimates)<2:
        return
    x,y = np.asarray(estimates).T
    if np.ptp(x)<.3:
        return
    slope,origin = np.polyfit(x,y,1)
    if max(abs(origin),abs(origin+slope))>3:
        return
    return float(origin),float(slope),float(a.shape[1]-hi),x,y


def trial_retrack(reference,actual,shape,items,source,unit):
    """仅对同一原生段按原空格拆分后的第二轮试排。禁止影响富文本和脚标。"""
    if len(items)!=1 or not source or len(source.get('runs',()))!=1:
        return
    row=items[0]
    if (source['runs'][0].get('shift') or row.get('manualReview') or row.get('failure')
            or row.get('evidence')!='matched' or not row.get('pdfBox') or row.get('passed')
            or shape.rotation not in (0,90,270) or shape.text!=source.get('text') or len(shape.text_frame.paragraphs)!=1
            or not CJK.search(shape.text) or not re.search(r'[A-Za-z0-9]',shape.text)):
        return
    runs=shape.text_frame.paragraphs[0].runs
    if (len(runs)<2 or not any(r.text.endswith(' ') for r in runs)
            or any(r._r.rPr is None or not r.font.size or r.font.size!=runs[0].font.size
                   or r._r.rPr.get('baseline','0')!='0' for r in runs)):
        return
    em=runs[0].font.size/unit
    motion=line_motion(reference,actual,row,shape.rotation,em)
    if motion is None:
        return
    origin,total,slack,xs,ys=motion
    anchor={PP_ALIGN.LEFT:0,PP_ALIGN.CENTER:.5,PP_ALIGN.RIGHT:1}.get(shape.text_frame.paragraphs[0].alignment)
    n=len(shape.text)-1
    if anchor is None or not n or abs(total/n)>.04*em:
        return
    # 只在原本就有的空格处分出独立尾词。其余字距调整始终作用于整行。
    prefix,_,tail=runs[-1].text.rpartition(' ')
    clamp=bool(prefix) and len(tail)>=3 and not prefix.endswith(' ')
    direction={0:0,90:1,270:-1}[shape.rotation]
    def edit(along,spacing,**options):
        options['retrack']=round(spacing*unit/127)
        options['dy' if direction else 'dx']=round(float(along)*(direction or 1),4)
        return options
    # 当行末笔画位置建议向外伸长时，优先把伸长量从末尾词组内部收回。
    # 原生字距有量化台阶，每侧都保留小幅缓冲，最后仍以实测中心和原框验收。
    if clamp and slack<0 and origin+total>1:
        for factor in (1.,.75,.875):
            shift,slope=origin*factor,total*factor
            for pad in (.2,.8,1.4):
                contraction=shift+slope+pad
                narrow=contraction/(len(tail)-1)
                if narrow>.045*em:
                    continue
                for x in (0,-.22,.22):
                    yield edit(shift+x+anchor*(slope-contraction),slope/n,
                               tailTracking=round(-narrow*unit/127))
        return
    if clamp and len(xs)>=4:
        # 单位与主词的字距误差方向可能相反。用同一个断点拟合两段，
        # 保留连续的首尾位置，只有整段均匀字距可调。
        brk=(len(shape.text)-len(tail))/n
        knots=np.maximum(0,xs-brk)/(1-brk)
        if np.count_nonzero(knots):
            A=np.stack([np.ones(len(xs)),xs,knots],axis=1)
            start,stretch,end=np.linalg.lstsq(A,ys,rcond=None)[0]
            if (abs(stretch/n)<.03*em and abs(start)<2 and abs(start+stretch+end)<3
                    and abs(end/(len(tail)-1))<.04*em):
                for f in (1.,.7):
                    for x in (0,-.18,.18):
                        yield edit((start+anchor*(stretch+end))*f+x,f*stretch/n,
                                   tailTracking=round(f*end/(len(tail)-1)*unit/127))
    for slope in (total,total+.5,total-.5):
        shift=origin+(total-slope)*.5
        for x in (0,-.18,.18):
            yield edit(shift+x+anchor*slope,slope/n)
    # 若只需调整交界处的附加空隙，不去改变词内字距。
    count=sum(r.text.endswith(' ') for r in runs)
    for add in (total/count,-.20,.20):
        if abs(add)<.03*em:
            yield edit(origin+total*.5+(anchor-.5)*count*add,0,gapTracking=round(add*unit/127))
    # 原生字号可见分档约为 0.1 磅。改变字高的同时按实测总宽补偿字距。
    width=row['pdfBox'][2+int(bool(direction))]-row['pdfBox'][int(bool(direction))]
    for sign in (-1,1):
        ratio=sign*1270/runs[0].font.size
        if abs(ratio)>.01:
            continue
        for x in (0,-.18,.18):
            yield edit(origin+x+anchor*total,(total-width*ratio)/n,sizePercent=ratio*100)


def retrack(para,choice):
    """单段标签的统一字距增量。原中西文交界的“字符加空格”段有两个间隙。"""
    for run in para.runs:
        props=run._r.rPr
        factor=2 if run.text.endswith(' ') else 1
        extra=choice.get('gapTracking',0) if factor==2 else 0
        props.set('spc',str(int(props.get('spc','0'))+factor*choice['retrack']+extra))

    if 'tailTracking' in choice:
        last=para.runs[-1]
        content,space,tail=last.text.rpartition(' ')
        if not content or len(tail)<3:
            raise ValueError('Expected an existing, independently spaced final word')
        prefix=deepcopy(last._r)
        prefix.find(qn('a:t')).text=content+space
        last._r.addprevious(prefix)
        last.text=tail
        props=last._r.rPr
        props.set('spc',str(int(props.get('spc','0'))+choice['tailTracking']))


def fit_edges(choices,shape,items,glyphs,unit):
    """只救援校验已失败的溢出标签，不能把原本在框内的字挤到边界。"""
    if not glyphs or not choices or len(items)!=1 or not items[0].get('spacingOverflow'):
        return
    base=choices[0]
    if not base.get('gaps') or 'tracking' not in base or shape.rotation:
        return
    # 横排的首尾字形中心已由 text_sites 确认。根据实际对齐方式分配
    # 可增加的行宽。原文本、原可见字形约束、原评分框在试排后逐一重验。
    para=shape.text_frame.paragraphs[0]
    anchor={PP_ALIGN.LEFT:0,PP_ALIGN.CENTER:.5,PP_ALIGN.RIGHT:1}.get(para.alignment)
    if anchor is None or len(para.runs)!=1:
        return
    lo,_,hi,_=items[0]['box']
    first,last=[sum(g[::2])/2+base.get('dx',0) for g in (glyphs[0],glyphs[-1])]
    room=min((first-lo)/anchor if anchor else float('inf'),
             (hi-last)/(1-anchor) if anchor<1 else float('inf'))
    n=len(shape.text)-1
    gaps=base['gaps']
    length=(n*base['tracking']+sum(gaps.values()))*127/unit
    if length<=room:
        return
    for guard in (.2,.65,1.2,2.):
        shrink=(length-room+guard)/(n+len(gaps))
        if shrink<=.04*para.runs[0].font.size/unit:
            step=round(shrink*unit/127)
            yield dict(base,tracking=base['tracking']-step,gaps={i:v-step for i,v in gaps.items()})
