"""Review a rendered native deck against ordered reference PNGs, optionally adjust baselines."""
import sys,re,zipfile,numpy as np
import pymupdf as fitz
from PIL import Image
from pptx import Presentation
from pathlib import Path
from io import BytesIO
from pptx_checks import WIDTH, HEIGHT, reference_frame, inspect_frame, save_crops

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
 unit=prs.slide_width/width;problems=[];edits=[];scores=[];moved=0
 for i,(page,slide,ref) in enumerate(zip(doc,prs.slides,refs)):
  entry=manifest[i] if manifest is not None else {}
  if abs(page.rect.width/page.rect.height-width/height)>=.001:raise ValueError('Expected a 16:9 PDF')
  a=reference_frame(ref,entry.get("aspect"))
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
  row=inspect_frame(a,b,ref,endpoints,unit,wires=entry.get('wires',()))
  row.update(slide=i+1,source=entry.get('source'),sourcePage=entry.get('page'))
  if crops is not None:save_crops(a,b,row['checks'],crops,i+1)
  checks.append(row)
  lines=[s for block in page.get_text('dict')['blocks'] for line in block.get('lines',[]) for s in line['spans']]
  fonts=set()
  for s in lines:
   if re.search('[一-龥]',s['text']):
    fonts.add(s['font'])
    if not re.search('Songti|PingFang|Heiti|SimSun|YaHei|NotoSansCJK',s['font'],re.I):problems.append((i+1,s['font'],s['text']))
  if not fonts and any(re.search('[一-龥]',getattr(q,'text','')) for q in slide.shapes):problems.append((i+1,'missing Chinese'))
  A,B=[np.asarray(img.convert('L'),dtype=np.int16) for img in [a,b]]
  err=np.abs(A-B);mask=(A<225)|(B<225);moves=[];nt=0
  for q in slide.shapes:
   if q._element.tag.endswith('}pic'):raise ValueError('picture on page '+str(i+1))
   if not getattr(q,'text',''):continue
   nt+=1
   if q.rotation:continue
   l,t,w,h=[round(v/unit) for v in (q.left,q.top,q.width,q.height)]
   # Bound the search to the central text band, avoiding box borders.
   x=max(0,l);r=min(width,l+w);y=max(8,t+round(.09*h));z=min(height-8,t+round(.91*h))
   if r<=x or z-y<5:continue
   band=B[y:z,x:r];limit=min(7,max(1,round(.16*h)))
   def loss(d):return np.abs(A[y+d:z+d,x:r]-band).mean()
   start=loss(0);best=min(range(-limit,limit+1),key=lambda d:loss(d)+abs(d)*.55)
   if best and loss(best)<start*.91:
    moves.append(best)
    if nextfile:q.top+=round(best*unit)
  scores.append(float(err.mean()));moved+=len(moves)
  print(Path(ref).stem,'N',len(slide.shapes),'text',nt,'CJK',','.join(sorted(fonts)),'MAE',round(err.mean(),3),'ink',round(err[mask].mean(),2) if mask.any() else None,'moves',len(moves),'gate',checks[-1]['passed'])
  # Native-object edit and reopen test uses a disposable in-memory copy.
  edits.append([next((q for q in slide.shapes if getattr(q,'text','')),None)]+[next((q for q in slide.shapes if q._element.tag.endswith('}'+k) and not getattr(q,'text','')),None) for k in ('sp','cxnSp')])
 if problems:raise ValueError(str(problems[:12]))
 if nextfile:
  if Path(deck).resolve()==Path(nextfile).resolve():raise ValueError('use a new candidate path')
  prs.save(nextfile)
 for q,box,edge in edits:
  if q is not None:q.text='回读测试'
  for item in (box,edge):
   if item is not None:item.left=123456
 buf=BytesIO();prs.save(buf);buf.seek(0)
 for slide,items in zip(Presentation(buf).slides,edits):
  for j,obj in enumerate(items):
   if obj is None:continue
   new=next(q for q in slide.shapes if q.shape_id==obj.shape_id)
   if not (new.text=='回读测试' if not j else new.left==123456):raise ValueError('Native edit roundtrip failed')
 if evidence is not None:evidence.extend(checks)
 elif not all(row['passed'] for row in checks):raise ValueError('Rendered page or local region failed comparison')
 return scores,moved
if __name__=='__main__':
 review(sys.argv[1],sys.argv[2],sys.argv[4:],None if sys.argv[3]=='-' else sys.argv[3])
