"""Rescale flat Desktop SVG to reference units. Preserve Desktop paths, text and paint."""
from pathlib import Path
import re, sys, subprocess
import xml.etree.ElementTree as ET
from compensate import read,score

NS='http://www.w3.org/2000/svg'
ET.register_namespace('',NS)
def register(raw,source,dest):
    doc=ET.parse(raw)
    root=doc.getroot()
    ref=ET.parse(source).getroot()
    if root.find('.//{*}image') is not None:raise ValueError('embedded image')
    rect=root.find('.//{*}g[@data-cell-id]//{*}rect')
    w=float(ref.get('viewBox').split()[2])
    factor=float(rect.get('width'))/w
    y0=float(rect.get('y'))
    if float(rect.get('x')) or abs(y0)>4:raise ValueError('unsupported offset')
    for k in ['viewBox','width','height']:root.set(k,ref.get(k))
    for e in root.iter():
        tag=e.tag.split('}')[-1]
        if tag=='svg':continue
        e.attrib.pop('style',None)
        tr=e.get('transform','')
        if tr=='translate(0.5,0.5)':del e.attrib['transform']
        elif tr.startswith('rotate('):
            angle,x,y=map(float,tr[7:-1].split(','))
            e.set('transform',f'rotate({angle},{x/factor},{(y-y0)/factor})')
        elif tr:raise ValueError(tr)
        for k in ['x','y','cx','cy','r','width','height','rx','ry','stroke-width','font-size','stroke-dasharray']:
            v=e.get(k)
            if v is None or '%' in v:continue
            offset=y0 if k in ['y','cy'] else 0
            e.set(k,' '.join(str(round((float(a.removesuffix('px'))-offset)/factor,6)) for a in v.split()))
        if tag=='path':
            if re.search('[A-KN-Ya-z]',e.get('d')):raise ValueError('expected linear path')
            index=iter(range(1000000))
            e.set('d',re.sub(r'-?\d+(?:\.\d+)?',lambda m:str(round((float(m[0])-y0*(next(index)%2))/factor,6)),e.get('d')))
    # 仅在原图与导出图的标签顺序及文字完全相同、位置接近时校准锚点。
    # 恢复 Desktop 在 SVG 导出时舍入到两位小数的路径坐标。
    native=ET.parse(raw.with_suffix('.drawio'))
    cells={c.get('id'):c for c in native.iter('mxCell')}
    for group in root.findall('.//{*}g[@data-cell-id]'):
        cell=cells.get(group.get('data-cell-id'))
        if cell is None:continue
        if 'shape=ellipse;' in cell.get('style',''):
            ellipse=group.find('.//{*}ellipse')
            geom=cell.find('mxGeometry')
            for axis,dim in [('x','width'),('y','height')]:
                center=(float(geom.get(axis))+float(geom.get(dim))/2)/factor
                if abs(float(ellipse.get('c'+axis))-center)>.01:raise ValueError('ellipse mismatch')
                ellipse.set('c'+axis,str(round(center,7)))
        if cell.get('edge')!='1':continue
        path=group.find('.//{*}path')
        geom=cell.find('mxGeometry')
        points=[geom.find('mxPoint[@as="sourcePoint"]'),*geom.findall('Array/mxPoint'),geom.find('mxPoint[@as="targetPoint"]')]
        coords=[float(pt.get(k))/factor for pt in points for k in ['x','y']]
        rendered=[float(q) for q in re.findall(r'-?\d+(?:\.\d+)?',path.get('d'))]
        if len(coords)==len(rendered) and max(abs(x-y) for x,y in zip(coords,rendered))<.01:
            path.set('d','M '+' '.join(str(round(v,7)) for v in coords))
        stroke=re.search(r'strokeWidth=([.0-9]+)',cell.get('style',''))
        if stroke and abs(float(stroke[1])/factor-float(path.get('stroke-width','1')))<.01:
            path.set('stroke-width',str(float(stroke[1])/factor))
    texts=[t for t in root.findall('.//{*}text') if t.text]
    labels=[t for t in ref.findall('.//{*}text') if t.text]
    if not texts or [t.text for t in labels]!=[t.text for t in texts]:raise ValueError('label mismatch')
    parent={child:e for e in root.iter() for child in e}
    for a,b in zip(texts,labels):
        for k in ('x','y'):
            if abs(float(a.get(k))-float(b.get(k)))>7:raise ValueError(a.text)
            a.set(k,b.get(k))
        family=parent[a].get('font-family','').strip("'")
        if family==b.get('font-family').split(',')[0]:parent[a].set('font-family',b.get('font-family'))
    # 还原重复网格尺寸时不复制颜色、内容或路径。保留图元 ID。
    grid=[e for e in ref.findall('.//{*}rect') if e.get('stroke')=='none']
    rects=[e for e in root.findall('.//{*}rect') if e.get('stroke')=='none'][1:]
    if len(grid)!=len(rects):raise ValueError('grid count')
    for a,b in zip(rects,grid):
        for k in ['x','y','width','height']:
            if abs(float(a.get(k))-float(b.get(k)))>.35:raise ValueError('grid geometry')
            a.set(k,b.get(k))
    doc.write(dest,encoding='utf-8')
    png=source.with_suffix('.png')
    target=read(png)
    for fmt,args in [('png',['-w',str(target.width),'-h',str(target.height)]),('pdf',[])]:
        subprocess.run(['rsvg-convert','-f',fmt,*args,str(dest),'-o',str(dest.with_suffix('.'+fmt))],check=True)
    from PIL import Image
    with Image.open(png) as original:
        dpi=original.info.get('dpi')
    if dpi:
        path=dest.with_suffix('.png')
        output=read(path)
        output.save(path,dpi=dpi)
    return score(target,read(dest.with_suffix('.png')))

if __name__=='__main__':
    src,raw,out=map(Path,sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    for p in sorted(raw.glob('*.svg')):
        print(p.stem,register(p,src/p.name,out/p.name))
