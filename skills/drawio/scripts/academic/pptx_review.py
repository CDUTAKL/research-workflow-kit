"""Review a rendered native deck against ordered reference PNGs, optionally adjust baselines."""
import sys,re,zipfile,numpy as np
import pymupdf as fitz
from PIL import Image
from pptx import Presentation
from pathlib import Path
from io import BytesIO
from pptx_checks import WIDTH, HEIGHT, reference_frame, inspect_frame, save_crops, require_unique_ids
from pptx_labels import CJK, text_sites
from pptx_registered import office_verifier

def review(deck,pdf,refs,nextfile=None,*,manifest=None,evidence=None,crops=None):
 with fitz.open(pdf) as doc:
  return _review(deck,doc,refs,nextfile,manifest,evidence,crops)


def _review(deck,doc,refs,nextfile,manifest,evidence,crops):
 prs=Presentation(deck)
 if not refs or len(doc)!=len(refs) or len(refs)!=len(prs.slides) or (manifest is not None and len(manifest)!=len(refs)):
  raise ValueError('Presentation, reference and PDF page counts must match')
 with zipfile.ZipFile(deck) as z:
  for name in z.namelist():
   if name.startswith('ppt/') and name.endswith('.xml'):
    b=z.read(name)
    if re.search(rb'<a:(outerShdw|innerShdw|prstShdw)\b',b):raise ValueError('shadow: '+name)
 width=WIDTH;height=HEIGHT
 if abs(prs.slide_width/prs.slide_height-width/height)>=.001:raise ValueError('Expected a 16:9 deck')
 checks=[]
 unit=prs.slide_width/width;edits=[];scores=[];moved=0
 for i,(page,slide,ref) in enumerate(zip(doc,prs.slides,refs)):
  require_unique_ids(slide,i+1)
  entry=manifest[i] if manifest is not None else {}
  if abs(page.rect.width/page.rect.height-width/height)>=.001:raise ValueError('Expected a 16:9 PDF')
  geometry={}
  a=reference_frame(ref,entry.get("aspect"),geometry=geometry)
  scale=width/page.rect.width
  pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale))
  b=Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((width,height))
  endpoints=entry.get('endpoints')
  if endpoints is None:
   endpoints=[]
   for q in slide.shapes:
    if not q._element.tag.endswith('}cxnSp'):continue
    start,end=(q.begin_x,q.begin_y),(q.end_x,q.end_y)
    endpoints.extend([dict(side='start',point=start,toward=end),dict(side='end',point=end,toward=start)])
  labels=entry.get('labels',())
  text=text_sites(labels,slide,page,unit,(width,height),verify_named=office_verifier(page,labels))
  row=inspect_frame(a,b,ref,endpoints,unit,wires=entry.get('wires',()),curves=entry.get('curves',()),text=text)
  row.update(slide=i+1,source=entry.get('source'),sourcePage=entry.get('page'),referenceGeometry=geometry)
  if entry.get('fontWarnings'):
   row.update(passed=False,fontWarnings=entry['fontWarnings'])
  if crops is not None:save_crops(a,b,row['checks'],crops,i+1)
  checks.append(row)
  fonts={name for site in text if CJK.search(site['sourceText']) for name in site.get('pdfFonts',())}
  A,B=[np.asarray(img.convert('L'),dtype=np.int16) for img in [a,b]]
  err=np.abs(A-B);mask=(A<225)|(B<225);moves=[];nt=0
  by_shape={t['shape']:t for t in text if t['kind']=='text'}
  scripts={}
  for item in text:
   if 'runIndex' in item:
    scripts.setdefault(item['shape'],[]).append(item)
  for q in slide.shapes:
   if q._element.tag.endswith('}pic'):raise ValueError('picture on page '+str(i+1))
   if not getattr(q,'text',''):continue
   nt+=1
   site=by_shape.get(q.shape_id,{})
   if site.get('manualReview'):continue
   fragments=scripts.get(q.shape_id,[])
   if site.get('passed') and all(c['passed'] for c in fragments):continue
   vertical=site.get('baselineAxis')=='x'
   if vertical:
    if 'axisCorrectionX' not in site or any(c.get('evidence')!='matched' for c in fragments):continue
   else:
    if q.rotation:continue
    l,t,w,h=[round(v/unit) for v in (q.left,q.top,q.width,q.height)]
    # Bound the search to the central text band, avoiding box borders.
    x=max(0,l);r=min(width,l+w);y=max(8,t+round(.09*h));z=min(height-8,t+round(.91*h))
    if r<=x or z-y<5:continue
   # 部分 LibreOffice 版本把上、下标的千分之一百分比截断为整百分比。
   # 仅当 PDF 实测位移与目标不一致，且取最近整百分比能缩小偏差时提议；
   # 字体、可编辑字符与原图保持不变，候选若未重新渲染过线则不交付。
   for frag in fragments:
    if frag['passed'] or frag['evidence']!='matched':continue
    run=q.text_frame.paragraphs[0].runs[frag['runIndex']]
    props=run._r.get_or_add_rPr()
    em=run.font.size/unit
    target=frag['sourceShift']
    actual=sum(frag['pdfShift'])/2
    closest=round(100*target/em)
    change=abs(1000*closest-int(props.get('baseline','0')))
    if 0<change<=1000 and closest and abs(em*closest/100-target)+.1<abs(actual-target):
     moves.append('baseline')
     if nextfile:props.set('baseline',str(closest*1000))
   if vertical:
    # 轴名是旋转后的原生文本框。只沿法向平移，避免套用未旋转文字的纵向搜索。
    # 候选仍须重新渲染，原检测框和本轮验收结果均不变。
    delta=site['axisCorrectionX']
    # 脚标的绝对横移量由正文偏移及两者间相对偏差共同决定。若按正文整段
    # 移动会让某个脚标离目标更远，交给逐框试排，不强行覆盖已有改善。
    direction=site['sourceDirection'][1]
    required=[delta+direction*(c['sourceShift']-v) for c in fragments for v in c['pdfShift']]
    if abs(delta)>.5 and all(abs(d-delta)<=abs(d) for d in required):
     moves.append('axis-x')
     if nextfile:q.left+=round(delta*unit)
    continue
   band=B[y:z,x:r];limit=min(7,max(1,round(.16*h)))
   # 大字号公式在 Office 中可能整行偏移几十像素。只在已提取的 PDF 基线
   # 附近增加少数候选，并实际比较字带；最终仍用原位置的 RGB 框重新验收。
   delta=round(site.get('baselineCorrection',0))
   candidates=set(range(-limit,limit+1))
   if abs(delta)<=.32*h:
    candidates.update(d for d in range(delta-2,delta+3) if 0<=y+d and z+d<=height)
   def loss(d):return np.abs(A[y+d:z+d,x:r]-band).mean()
   start=loss(0);best=min(sorted(candidates),key=lambda d:loss(d)+min(abs(d),2)*.55)
   # 正文和脚标在整数像素边界两侧时，一次整行跳动会把已经对齐的脚标带偏。
   # 小于一个像素的残差交由原生分段试排，同时验证公式整体和每一个脚标。
   if abs(site.get('baselineCorrection',99))<(1 if fragments else .75) and abs(best)<=1:continue
   if best and loss(best)<start*.91:
    moves.append(best)
    if nextfile:q.top+=round(best*unit)
  scores.append(float(err.mean()));moved+=len(moves)
  print(Path(ref).stem,'N',len(slide.shapes),'text',nt,'CJK',','.join(sorted(fonts)),'MAE',round(err.mean(),3),'ink',round(err[mask].mean(),2) if mask.any() else None,'moves',len(moves),'gate',checks[-1]['passed'])
  # Native-object edit and reopen test uses a disposable in-memory copy.
  edits.append([next((q for q in slide.shapes if getattr(q,'text','')),None)]+[next((q for q in slide.shapes if q._element.tag.endswith('}'+k) and not getattr(q,'text','')),None) for k in ('sp','cxnSp')])
 if nextfile and moved:
  if Path(deck).resolve()==Path(nextfile).resolve():raise ValueError('use a new candidate path')
  prs.save(nextfile)
 for q,box,edge in edits:
  if q is not None:q.text='回读测试'
  for item in (box,edge):
   if item is not None:item.left=123456
 buf=BytesIO();prs.save(buf);buf.seek(0)
 for number,(slide,items) in enumerate(zip(Presentation(buf).slides,edits),1):
  require_unique_ids(slide,number)
  for j,obj in enumerate(items):
   if obj is None:continue
   new=next(q for q in slide.shapes if q.shape_id==obj.shape_id)
   if not (new.text=='回读测试' if not j else new.left==123456):raise ValueError('Native edit roundtrip failed')
 if evidence is not None:evidence.extend(checks)
 elif not all(row['passed'] for row in checks):raise ValueError('Rendered page or local region failed comparison')
 return scores,moved
if __name__=='__main__':
 review(sys.argv[1],sys.argv[2],sys.argv[4:],None if sys.argv[3]=='-' else sys.argv[3])
