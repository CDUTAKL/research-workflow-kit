"""Render and gate every slide in a fresh output directory. Keep failed rounds for diagnosis."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from editable_pptx import export
from pptx_review import review


def run(folder, sources):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    manifest = export(sources, folder/'round1.pptx', libreoffice=True)
    refs = [page['reference'] for page in manifest]
    for ref in refs:
        if not ref.is_file():
            raise FileNotFoundError(f'Expected matching page reference {ref}')
    report = {'renderer':'LibreOffice', 'selected':None, 'rounds':[]}
    best = None
    with tempfile.TemporaryDirectory() as profile:
        for i in range(1,5):
            ppt = folder/f'round{i}.pptx'
            pdf = ppt.with_suffix('.pdf')
            subprocess.run(['soffice','-env:UserInstallation='+Path(profile).as_uri(),
                            '--headless','--convert-to','pdf','--outdir',str(folder),str(ppt)],
                           check=True, timeout=240)
            pages = []
            next_deck = folder/f'round{i+1}.pptx' if i<4 else None
            scores, moved = review(ppt,pdf,refs,next_deck,manifest=manifest,evidence=pages)
            passed = len(pages)==len(refs) and all(page['passed'] for page in pages)
            report['rounds'].append({'round':i,'pages':pages,'grayscaleMAE':scores,'passed':passed})
            # 先逐页和逐端点验收，再按整页误差择优。未过线的轮次只能用于诊断。
            if passed:
                if best and (sum(scores)>=sum(best) or any(a>b+.02 for a,b in zip(scores,best))):
                    break
                best = scores
                report['selected'] = i
            if not moved:
                break
    (folder/'qa.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n',
                                  encoding='utf8')
    if report['selected'] is None:
        raise ValueError(f'Final PPT comparison failed. Inspect {folder/"qa.json"}. No selected files.')
    for suffix in ('pptx','pdf'):
        shutil.copyfile(folder/f'round{report["selected"]}.{suffix}',folder/f'selected.{suffix}')
    print('Review selected.pdf visually before delivery.')
    return report


if __name__ == '__main__':
    run(sys.argv[1],sys.argv[2:])
