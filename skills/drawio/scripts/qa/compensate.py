"""Bounded Desktop calibration for trusted flat SVG/native draw.io pairs."""
from pathlib import Path
import argparse,json,subprocess,shutil,tempfile,re,math
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image,ImageChops


def read(p):
    with Image.open(p) as im:
        bg=Image.new('RGB',im.size,'white')
        bg.paste(im,mask=im.convert('RGBA').getchannel('A'))
        return bg


def score(ref,im):
    a,b=[np.asarray(x,dtype=np.int16) for x in (ref,im.resize(ref.size))]
    use=(a.min(2)<245)|(b.min(2)<245)
    if not use.any():
        raise ValueError('blank input')
    return float(abs(a-b)[use].mean()/255)


def check(tree):
    cells=list(tree.iter('mxCell'))
    if len(tree.findall('diagram'))!=1 or len(cells)<4:
        raise ValueError('expected a single uncompressed page')
    labels=[(c.get('id'),c.get('value')) for c in cells if c.get('vertex') and c.get('value')]
    if not labels or any('image=' in c.get('style','') or 'shape=image' in c.get('style','') for c in cells):
        raise ValueError('expected editable text and native shapes')
    return labels,[(c.get('id'),c.get('parent'),c.get('edge'),c.get('style')) for c in cells]


def background(tree):
    model=tree.find('.//mxGraphModel')
    for c in tree.iter('mxCell'):
        if 'locked=1' in c.get('style','') and 'shape=rectangle' in c.get('style',''):
            g=c.find('mxGeometry')
            if float(g.get('width'))==float(model.get('pageWidth')) and float(g.get('height'))==float(model.get('pageHeight')):
                return model,g
    raise ValueError('missing locked full-page rectangle')


def shift(ref,img,box,limit):
    # 局部搜索仅移动文字锚点，保留字体、公式与图元。噪声不足以触发移动。
    x,y,r,b=box
    def error(dx,dy):
        d=ImageChops.difference(ref.crop(box),img.crop((x-dx,y-dy,r-dx,b-dy)))
        return sum(i*k for i,k in enumerate(d.histogram()))
    start=error(0,0)
    if not start:return 0,0
    best=(start,0,0)
    for axis in (1,0):
        for step in range(1,limit+1):
            for sign in [-1,1]:
                dx,dy=best[1:]
                if axis:dy=step*sign
                else:dx=step*sign
                val=error(dx,dy)
                if val<best[0]:best=val,dx,dy
    return best[1:] if best[0]<start*.975 else (0,0)


def adjust(tree,ref,img,stage):
    model,bg=background(tree)
    scale=ref.width/float(bg.get('width'))
    dh=(ref.height-img.height)/scale
    if abs(dh)>6:raise ValueError('canvas mismatch exceeds trim allowance')
    if stage==1 or dh:
        delta=dh if stage!=1 else (-1.5 if -2.5<dh<0 else dh)
        h=str(float(bg.get('height'))+delta)
        bg.set('height',h)
        model.set('pageHeight',h)
    ref=ref.convert('L')
    img=img.convert('L')
    changed=0
    for c in tree.iter('mxCell'):
        s=c.get('style','')
        if not c.get('vertex') or c.get('locked')=='1' or 'locked=1' in s:continue
        g=c.find('mxGeometry')
        x,y,w,h=[float(g.get(k,0)) for k in ['x','y','width','height']]
        if s.startswith('text;') and c.get('value') and w==h==0:
            f=float(re.search(r'fontSize=([.0-9]+)',s)[1])
            if stage==1:
                # 仅对原先以字体中心定位的文本尝试基线补偿，防止标题越出页顶。
                g.set('y',str(max(f*.5+5.5,y-.165*f+.5)))
                continue
            px=x*scale
            py=(y+.16*f)*scale
            size=f*scale
            span=sum(1 if ord(a)>0x2fff else .55 for a in c.get('value'))*size
            left=px-(0 if 'align=left;' in s else span if 'align=right;' in s else span/2)
            box=tuple(map(round,(max(0,left-3),max(0,py-size*.48),min(ref.width,left+span+3),min(ref.height,py+size*.48))))
            dx,dy=shift(ref,img,box,6 if stage==2 else 2)
            if dx or dy:
                changed+=1
                g.set('x',str(x+dx/scale))
                g.set('y',str(max(f*.5+5.5,y+dy/scale)))
        elif stage>=3 and 'shape=rectangle;' in s and 'strokeColor=none;' in s and 0<max(w,h)*scale<80 and min(w,h)*scale>2:
            # 只调整无边框、密集重复的矩阵格，中心不变。
            if (round(w,2),round(h,2)) not in dense_sizes(tree):continue
            gap=(.25 if stage==3 else -.25 if stage==4 else .1 if stage==5 else -.1)/scale
            for k,value in zip(('x','y','width','height'),(x-gap/2,y-gap/2,w+gap,h+gap)):
                g.set(k,str(value))
    return changed


def dense_sizes(tree):
    from collections import Counter
    if not hasattr(tree,'dense'):
        counts=Counter((round(float(c[0].get('width')),2),round(float(c[0].get('height')),2))
                       for c in tree.iter('mxCell') if 'shape=rectangle;' in c.get('style','') and 'strokeColor=none;' in c.get('style',''))
        tree.dense={k for k,v in counts.items() if v>=25}
    return tree.dense


def export(folder,fmt,width):
    with tempfile.TemporaryDirectory() as profile:
        args=['drawio','--user-data-dir='+profile,'-x','-f',fmt]
        if fmt=='png':args+=['--width',str(width)]
        subprocess.run(args+['-o',str(folder),str(folder)],check=True,timeout=300)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--rounds',type=int,choices=range(3,7),default=4)
    args=parser.parse_args()
    src=args.source.resolve()
    out=args.output.resolve()
    files=sorted(src.glob('*.drawio'))
    names=[p.stem for p in files]
    widths={read(src/(n+'.png')).width for n in names}
    if len(widths)!=1:raise ValueError('one nonempty equal-width batch required')
    width=widths.pop()
    out.mkdir(parents=True,exist_ok=False)
    history={n:[] for n in names}
    best={}
    for stage in range(args.rounds+1):
        folder=out/str(stage)
        folder.mkdir()
        for n in names:
            f=n+'.drawio'
            tree=ET.parse((best[n] if stage else src)/f)
            if stage:adjust(tree,read(src/(n+'.png')),read(best[n]/(n+'.png')),stage)
            tree.write(folder/f,encoding='utf-8')
            if check(ET.parse(folder/f))!=check(ET.parse(src/f)):raise ValueError('editability regression')
        export(folder,'png',width)
        for n in names:
            ref=read(src/(n+'.png'))
            im=read(folder/(n+'.png'))
            err=score(ref,im)
            history[n].append(dict(round=stage,error=err,size=im.size))
            if not stage or (im.size==ref.size and err<history[n][int(best[n].name)]['error']):
                best[n]=folder
            print(n,stage,im.size,err,flush=True)
        (out/'metrics.json').write_text(json.dumps(history,indent=2))
    final=out/'best'
    final.mkdir()
    for n in names:
        for ext in ['.drawio','.png']:shutil.copy2(best[n]/(n+ext),final)
    (out/'selected.json').write_text(json.dumps({n:int(best[n].name) for n in names}))
    export(final,'svg',width)


if __name__=='__main__':
    main()
