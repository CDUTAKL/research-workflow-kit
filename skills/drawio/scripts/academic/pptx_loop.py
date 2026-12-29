"""Render and gate every slide in a fresh output directory. Keep failed rounds for diagnosis."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from editable_pptx import export
from pptx_review import review


def write_report(folder, report):
    (folder/'qa.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n',
                                  encoding='utf8')


def deck_key(path):
    """按实际演示内容去重。ZIP 时间、压缩与文件顺序不能让同一套幻灯片变成新候选。"""
    digest = hashlib.sha256()
    with zipfile.ZipFile(path) as deck:
        for name in sorted(n for n in deck.namelist() if n.startswith('ppt/')):
            digest.update(name.encode('utf8') + b'\0')
            digest.update(hashlib.sha256(deck.read(name)).digest())
    return digest.hexdigest()


def render_rounds(folder, sources, report, staging):
    candidate = staging/'round1.pptx'
    manifest = export(sources, candidate, libreoffice=True)
    refs = [page['reference'] for page in manifest]
    report['fontWarnings'] = [
        dict(item, slide=i, source=entry['source'], sourcePage=entry['page'])
        for i,entry in enumerate(manifest,1) for item in entry.get('fontWarnings',())]
    missing = [{'slide':i,'source':entry['source'],'sourcePage':entry['page'],
                'reference':entry['reference'].name,'reason':'Missing reference PNG'}
               for i,entry in enumerate(manifest,1) if not entry['reference'].is_file()]
    if missing:
        report['errors'] = missing
        raise FileNotFoundError(f'Expected matching page reference {missing[0]["reference"]}. Inspect {folder/"qa.json"}.')
    best = None
    seen = {}
    profile = (staging/'profile').as_uri()
    for i in range(1,5):
        key = deck_key(candidate)
        if key in seen:
            report.update(stopReason='duplicate-candidate', duplicateOf=seen[key])
            break
        seen[key] = i
        subprocess.run(['soffice','-env:UserInstallation='+profile,
                        '--headless','--convert-to','pdf','--outdir',str(staging),str(candidate)],
                       check=True, timeout=240)
        # 输出目录只保留确实渲染过的轮次。停止、重复、无参考图或导出失败时，
        # 临时候选随 staging 目录删除，不会留下可误认成终稿的下一轮文件。
        ppt = folder/candidate.name
        pdf = ppt.with_suffix('.pdf')
        candidate.with_suffix('.pdf').rename(pdf)
        candidate.rename(ppt)
        pages = []
        next_deck = staging/f'round{i+1}.pptx' if i<4 and not report['fontWarnings'] else None
        scores, moved = review(ppt,pdf,refs,next_deck,manifest=manifest,evidence=pages,
                               crops=folder/f'round{i}-crops')
        passed = len(pages)==len(refs) and all(page['passed'] for page in pages)
        report['rounds'].append({'round':i,'pages':pages,'grayscaleMAE':scores,'passed':passed,
                                 'candidateKey':key,'suggestedMoves':moved})
        if report['fontWarnings']:
            report['stopReason'] = 'unspecified-font'
            break
        # 先逐页和逐端点验收，再按整页误差择优。未过线的轮次只能用于诊断。
        if passed:
            if best and (sum(scores)>=sum(best) or any(a>b+.02 for a,b in zip(scores,best))):
                report['stopReason'] = 'no-improvement'
                break
            best = scores
            report['selected'] = i
        if not moved or not next_deck:
            report['stopReason'] = 'no-moves' if not moved else 'round-limit'
            break
        candidate = next_deck


def run(folder, sources):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    report = {'renderer':'LibreOffice', 'selected':None, 'rounds':[]}
    try:
        with tempfile.TemporaryDirectory(dir=folder) as staging:
            render_rounds(folder,sources,report,Path(staging))
    except Exception as exc:
        report['selected'] = None
        report.setdefault('errors',[{'round':len(report['rounds'])+1,'reason':str(exc)}])
        write_report(folder,report)
        raise
    write_report(folder,report)
    if report['selected'] is None:
        reason = ('Declare missing font-family/font-size on the source or its parent.'
                  if report['fontWarnings'] else 'Final PPT comparison failed.')
        raise ValueError(f'{reason} Inspect {folder/"qa.json"}. No selected files.')
    for suffix in ('pptx','pdf'):
        shutil.copyfile(folder/f'round{report["selected"]}.{suffix}',folder/f'selected.{suffix}')
    chosen = report['rounds'][report['selected']-1]
    for page in chosen['pages']:
        if page.get('manualReview'):
            print(f"Manual review required on slide {page['slide']}: {page['manualReview']}")
    print('Review selected.pdf visually before delivery.')
    return report


if __name__ == '__main__':
    run(sys.argv[1],sys.argv[2:])
