"""Render and gate every slide in a fresh output directory. Keep failed rounds for diagnosis."""
import hashlib
import os
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx_evidence import source_evidence, digest, deck_key

from editable_pptx import export
from pptx_checks import require_unique_ids
from pptx_refine import dominance, label_groups, protect_labels, refine
from pptx_review import review
from pptx_strokes import calibrate, stroke_regressions


def write_report(folder, report):
    # Office 文件含生成时间与随机标识，原始字节每次会变。把这些摘要留在独立清单里，
    # 让同一组分数、裁片和原稿产生可逐字节复验的质量报告。再用摘要把两者绑定起来。
    exports = {}
    for row in report['rounds']:
        if 'exportSha256' in row:
            exports[str(row['round'])] = row.pop('exportSha256')
    (folder/'qa.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n',
                                  encoding='utf8')
    if exports:
        proof = dict(qaSha256=digest(folder/'qa.json'),exports=exports)
        (folder/'exports.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8')


def fixed_artwork(path, manifest):
    """把源标签和非文字图元分别锁定。错移一个箭头也不能当成字距改善。"""
    deck = Presentation(path)
    if len(manifest)!=len(deck.slides):
        raise ValueError('Unexpected artwork change in slide count')
    pages = []
    for number,(slide,source) in enumerate(zip(deck.slides,manifest),1):
        require_unique_ids(slide,number)
        labels = {item['shape'] for item in source['labels']}
        digest = hashlib.sha256()
        for obj in slide.shapes:
            # 按图层顺序检查。只允许指定文本框排版变化，字符、编号、图层和
            # 非文字图元的几何及样式必须原样保留，含不起眼的独立箭头尖。
            data = obj.text if obj.shape_id in labels else obj._element.xml
            digest.update(obj.shape_id.to_bytes(4,'big'))
            digest.update(hashlib.sha256(data.encode('utf8')).digest())
        pages.append(digest.digest())
    return pages


def preserve_verified(ppt, candidate, pages, proposed):
    """仅撤回覆盖实测改善的粗调。后续精调仍可在这些对象上继续试排。"""
    if not proposed or not candidate or not candidate.is_file():
        return []
    groups = label_groups(pages)
    verified = {}
    for key,prior in proposed.items():
        rows = groups.get(key,())
        actual = [r['error'] for r in rows]
        if (all(r.get('evidence')=='matched' for r in rows)
                and dominance(prior,actual) and actual!=prior):
            verified[key] = actual
    if not verified:
        return []
    source, target = Presentation(ppt), Presentation(candidate)
    retained = []
    for page in sorted({page for page,_ in verified}):
        old = {q.shape_id:q for q in source.slides[page].shapes}
        for q in target.slides[page].shapes:
            key = page,q.shape_id
            if key not in verified or old[q.shape_id]._element.xml==q._element.xml:
                continue
            # 只复制当前已经过整套导出验证的文字对象，保留别页及同页的其他调整。
            q._element.getparent().replace(q._element,old[q.shape_id]._element)
            retained.append(dict(slide=page+1,shape=q.shape_id,before=proposed[key],actual=verified[key]))
    if retained:
        target.save(candidate)
    return retained


def render_rounds(folder, sources, report, staging):
    sources = list(sources)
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
    report['inputSha256'] = source_evidence(manifest)
    def check_inputs():
        # 一份 draw.io 可能生成多页，只有首页对应一个新的源文件。
        if ([digest(s) for s in sources]!=[p['sourceSha256'] for p in manifest if p['page']==1]
                or source_evidence(manifest)!=report['inputSha256']):
            raise ValueError('Source, reference PNG or regions changed during native review')
    best = None
    seen = {}
    frozen = fixed_artwork(candidate,manifest)
    history = {}
    stroke_plan = None
    probed = 0
    attempted = set()
    changed = set()
    proposed = {}
    symbol_plans = []
    profile = (staging/'profile').as_uri()
    def render(path):
        subprocess.run(['soffice','-env:UserInstallation='+profile,
                        '--headless','--convert-to','pdf','--outdir',str(staging),str(path)],
                       check=True, timeout=240)
    for i in range(1,5):
        key = deck_key(candidate)
        if key in seen:
            report.update(stopReason='duplicate-candidate', duplicateOf=seen[key])
            break
        if i>1:
            actual = fixed_artwork(candidate,manifest)
            for page,(before,after) in enumerate(zip(frozen,actual),1):
                if before!=after:
                    raise ValueError(f'Unexpected artwork change on slide {page} during text calibration')
        seen[key] = i
        render(candidate)
        # 输出目录只保留确实渲染过的轮次。停止、重复、无参考图或导出失败时，
        # 临时候选随 staging 目录删除，不会留下可误认成终稿的下一轮文件。
        ppt = folder/candidate.name
        pdf = ppt.with_suffix('.pdf')
        candidate.with_suffix('.pdf').rename(pdf)
        candidate.rename(ppt)
        pages = []
        next_deck = staging/f'round{i+1}.pptx' if i<4 and not report['fontWarnings'] else None
        check_inputs()
        scores, moved = review(ppt,pdf,refs,next_deck,manifest=manifest,evidence=pages,
                               crops=folder/f'round{i}-crops')
        # 最后一轮可能直接入选，不能只等到下一轮开始才发现审核期间的替换。
        check_inputs()
        stamp = dict(pdf=digest(pdf),pptx=digest(ppt))
        problems = []
        if i>=2 and stroke_plan:
            problems = stroke_regressions(report['rounds'][0]['pages'],pages,stroke_plan)
            report.setdefault('strokeVerification',[]).append(dict(round=i,regressions=problems))
        passed = not problems and len(pages)==len(refs) and all(page['passed'] for page in pages)
        if symbol_plans:
            # 只读合并重导后的两份实际文件。试排 PDF 或整页评分不能替代最终逐字验证。
            from pptx_symbols import verify_deck
            checks = verify_deck(ppt,pdf,manifest,symbol_plans,pages,crops=folder/f'round{i}-crops')
            report.setdefault('symbolVerification',[]).append(dict(round=i,checks=checks))
            if len(checks)!=len(symbol_plans) or not all(item['passed'] for item in checks):
                report.update(stopReason='unverified-native-symbol',selected=None)
                report['rounds'].append(dict(round=i,pages=pages,grayscaleMAE=scores,passed=False,
                                             exportSha256=stamp,candidateKey=key,suggestedMoves=0,labelRegressions=[],
                                             preservedLabels=[]))
                break
        retained = preserve_verified(ppt,next_deck,pages,proposed) if moved else []
        if retained:
            moved = 0 if deck_key(next_deck)==key else max(1,moved-len(retained))
        restored = protect_labels(history,pages,ppt,next_deck)
        if restored:
            passed = False
            moved += len(restored)
        report['rounds'].append({'round':i,'pages':pages,'grayscaleMAE':scores,'passed':passed,
                                 'exportSha256':stamp,
                                 'candidateKey':key,'suggestedMoves':moved,'labelRegressions':restored,
                                 'preservedLabels':retained})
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
        # 首轮优先校正大幅基线偏移。第二轮起并行试排已稳定的标签，不再等待整套停止移动。
        # 若回退后恰好重复旧稿，用旧稿已实测的固定框证据试排遗漏对象，无需重复渲染。
        stroke_batch = None
        if i==1 and next_deck and not passed and os.environ.get('DRAWIO_FREEZE_STROKES')!='1' and any(
                'id' in t and not t.get('passed') and ('line' in t or 'directions' in t)
                for page in pages for t in page['checks']):
            stroke_batch = calibrate(ppt,manifest,render,next_deck,pages=pages)
            if stroke_batch['slides']:
                report['rounds'][-1]['typographyProbe'] = stroke_batch
            if stroke_batch['chosen']:
                stroke_plan = stroke_batch
                moved += len(stroke_plan['chosen'])
                report['rounds'][-1]['suggestedMoves'] = moved
                frozen = fixed_artwork(next_deck,manifest)
        if (next_deck and not passed and probed<2 and (not moved or i>=2) and
                not (stroke_batch and stroke_batch['slides'])):
            prior = seen.get(deck_key(next_deck)) if moved and next_deck.is_file() else None
            baseline = folder/f'round{prior}.pptx' if prior else ppt
            observations = report['rounds'][prior-1]['pages'] if prior else pages
            if not prior or set(label_groups(observations))-attempted:
                probe = refine(baseline,observations,refs,manifest,next_deck,render,
                               changed=changed if not prior else (),attempted=attempted)
                if probe:
                    report['rounds'][-1]['typographyProbe'] = dict(probe,baseline=baseline.name)
                    probed += int(bool(probe['slides']))
                    moved += len(probe['chosen'])
                    report['rounds'][-1]['suggestedMoves'] = moved
                    changed = {(entry['slide']-1,entry['shape']) for entry in probe['chosen']}
                    symbol_plans.extend(r for r in probe['chosen'] if 'naturalSymbol' in r.get('edit',{}))
                    proposed.update({(r['slide']-1,r['shape']):r['before']
                                     for r in probe['chosen'] if 'before' in r})
                    attempted.update((r['slide']-1,r['shape']) for r in probe.get('attempted',probe['chosen']))
        if not moved or not next_deck:
            report['stopReason'] = 'no-moves' if not moved else 'round-limit'
            break
        candidate = next_deck
    check_inputs()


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
