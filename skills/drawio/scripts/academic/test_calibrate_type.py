"""Offline tests for text calibration, independent of any thesis or private font."""
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

import numpy as np
from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.util import Pt

import calibrate_type as cal


class Typography(unittest.TestCase):
    def test_plain_label_reuses_one_verified_render(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            out=root/'results'
            out.mkdir()
            src=root/'input.svg'
            src.write_text('<svg viewBox="0 0 960 720"><text>Title</text></svg>',encoding='utf8')
            Image.new('RGB',(960,720),'white').save(src.with_suffix('.png'))
            src.with_suffix('.drawio').write_text(
                '<mxfile><mxGraphModel pageWidth="960" pageHeight="720"><mxCell id="2" parent="1" '
                'style="text;" value="Title"><mxGeometry x="0" y="0" width="90" height="32"/>'
                '</mxCell></mxGraphModel></mxfile>',encoding='utf8')
            deck=Presentation()
            slide=deck.slides.add_slide(deck.slide_layouts[6])
            slide.shapes.add_textbox(0,0,500000,360000).text='Title'
            deck.save(src.with_suffix('.pptx'))
            row=dict(index=0,kind='text',text='Title',face='Arial',size=15,
                     box=[0,0,90,32],parts=[dict(text='Title',box=[0,0,90,32])])
            def render(dest,scale,ref):
                for engine in cal.ENGINES:
                    Image.fromarray(ref).save(dest.parent/f'input-{engine}.png')
                (dest.parent/'input-ppt.pdf').write_bytes(b'pdf-fixture')
                return {k:ref for k in cal.ENGINES},dict(ppt_fonts=['Arial'])
            with patch.object(cal,'measure',return_value=[row]),patch.object(cal,'render',side_effect=render) as r:
                cal.run(src,out,None)
            self.assertEqual(r.call_count,1)
            report=json.loads((out/'input.json').read_text(encoding='utf8'))
            self.assertEqual(report['counts'],dict(draw=1,ppt=1))
            self.assertEqual([s['stage'] for s in report['reused']],['proposal','verification'])
            self.assertEqual((out/'input.pptx').read_bytes(),src.with_suffix('.pptx').read_bytes())
            self.assertFalse((out/'round1').exists())
            self.assertFalse((out/'check0').exists())

    def test_segments_preserve_symbols(self):
        for text in ['节点 A-15 与 24 h', '流量 12 × 4', '时段 08:15–10:15（本地）']:
            self.assertEqual(''.join(cal.tokens(text)), ''.join(text.split()))
        self.assertEqual(cal.tokens('τ(p) + g'), ['τ(p) + g'])
        self.assertEqual(cal.tokens('节点 A-15'), ['节点', 'A-15'])

    def test_fullwidth_bearings(self):
        self.assertLess(cal.bearing('（',20),0)
        self.assertGreater(cal.bearing('单位）',20),0)
        self.assertEqual(cal.bearing('（单位）',20),0)
        self.assertEqual(cal.bearing('h',20),0)

    def test_superscript_search(self):
        ref=np.full((90,90),255,np.uint8)
        actual=ref.copy()
        tile=np.random.default_rng(11).integers(0,255,(18,16),dtype=np.uint8)
        ref[30:48,30:46]=tile
        actual[18:36,32:48]=tile
        part={'box':[30,30,46,48]}
        self.assertEqual(cal.shift(ref,actual,part,46,True),[-2,12])
        self.assertEqual(cal.shift(ref,actual,part,46),[0,0])

    def test_letter_spacing_and_translation(self):
        rng=np.random.default_rng(12)
        im=np.full((80,200),255,np.uint8)
        ref=im.copy()
        ref[20:45,35:155]=rng.integers(0,255,(25,120),dtype=np.uint8)
        part={'box':[35,20,155,45],'text':'Example'}
        im[18:43,37:77]=ref[20:45,35:75]
        im[18:43,111:151]=ref[20:45,115:155]
        shift=cal.tracking(ref,im,part,60)
        self.assertEqual(shift[:2],[1,2])
        self.assertGreater(shift[2],0)
        self.assertIsNone(cal.tracking(ref,ref,part,60))

    def test_known_shift(self):
        ref=np.full((80,90),255,np.uint8)
        actual=ref.copy()
        tile=np.random.default_rng(42).integers(0,255,(20,18),dtype=np.uint8)
        ref[30:50,30:48]=tile
        actual[28:48,33:51]=tile
        self.assertEqual(cal.shift(ref,actual,{'box':[30,30,48,50]},40),[-3,2])

    def test_blank_or_outside_radius(self):
        a=np.ones((80,80),np.uint8)
        self.assertEqual(cal.shift(a,a,{'box':[10,10,25,25]},30),[0,0])
        self.assertIsNone(cal.locate(a,np.ones((90,90),np.uint8),30,30,2,2))

    def test_independent_renderer_selection_and_ties(self):
        errors=[dict(draw=[1,4],ppt=[3,2]),dict(draw=[2,3],ppt=[1,2])]
        plans=[dict(draw=[None,None],ppt=[None,None]),dict(draw=[1,2],ppt=[3,4])]
        self.assertEqual(cal.choose(errors,plans,[{},{}]),dict(draw=[None,2],ppt=[3,None]))

    def test_native_editing_and_font_mapping(self):
        with TemporaryDirectory() as folder:
            src=Path(folder)/'input'
            out=Path(folder)/'new'
            d=ET.Element('mxfile')
            root=ET.SubElement(d,'mxGraphModel',pageWidth='960',pageHeight='720')
            deck=Presentation()
            slide=deck.slides.add_slide(deck.slide_layouts[6])
            rows=[]
            for i,(txt,face,words) in enumerate([('节点 3','Arial',['节点','3']),('ℒ','STIX Two Math',['ℒ'])]):
                c=ET.SubElement(root,'mxCell',id=str(10+i),value=txt,parent='1',
                                style='text;align=center;fontFamily=Arial;')
                ET.SubElement(c,'mxGeometry',x='100',y='50',width='80',height='20')
                h=slide.shapes.add_textbox(Pt(75),Pt(37),Pt(60),Pt(15))
                h.text=txt
                rows.append(dict(index=i,size=12,text=txt,face=face,
                                 parts=[dict(text=t,box=[101+30*j,50,122+30*j,62]) for j,t in enumerate(words)]))
            ET.ElementTree(d).write(str(src)+'.drawio',encoding='utf-8')
            deck.save(src.with_suffix('.pptx'))
            plans=dict(draw=[None,[[0,1]]],ppt=[[[0,1],[1,0]],[[0,2]]])
            cal.build(src,out,rows,1,plans)
            self.assertEqual(cal.verify(out,rows,plans),dict(draw=2,ppt=3))
            s=Presentation(out.with_suffix('.pptx')).slides[0]
            pr=s.shapes[-1].text_frame.paragraphs[0].runs[0]._r.get_or_add_rPr()
            for tag in ['latin','ea','cs']:
                self.assertEqual(pr.find('{*}'+tag).get('typeface'),'STIX Two Math')
            self.assertEqual(len(Presentation(src.with_suffix('.pptx')).slides[0].shapes),2)

    def test_duplicate_ids_with_connectors_stop(self):
        deck=Presentation()
        slide=deck.slides.add_slide(deck.slide_layouts[6])
        a=slide.shapes.add_textbox(0,0,100,100)
        b=slide.shapes.add_textbox(0,0,100,100)
        b._element.xpath('.//p:cNvPr')[0].set('id',str(a.shape_id))
        b._element.append(cal.OxmlElement('a:stCxn'))
        with self.assertRaises(ValueError):
            cal.repair_ids(slide)


if __name__=='__main__':
    unittest.main()
