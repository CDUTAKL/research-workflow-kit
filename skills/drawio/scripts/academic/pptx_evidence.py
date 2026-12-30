"""Tie native and print comparisons to the exact files measured, independently of names."""
from hashlib import sha256
from pathlib import Path
import json
import zipfile


def digest(path):
    """大图和多页稿流式读取。清单记录内容指纹，不保存原文、文件路径或图像。"""
    h = sha256()
    with Path(path).open('rb') as stream:
        while chunk := stream.read(65536):
            h.update(chunk)
    return h.hexdigest()


def deck_key(path):
    """生成与复验用同一算法。ZIP 时间、压缩与文件顺序不能让同一套幻灯片变成新候选。"""
    h = sha256()
    with zipfile.ZipFile(path) as deck:
        for name in sorted(n for n in deck.namelist() if n.startswith('ppt/')):
            h.update(name.encode('utf8') + b'\0')
            h.update(sha256(deck.read(name)).digest())
    return h.hexdigest()


def source_evidence(records):
    # 按实际参考图逐页绑定。多页 draw.io 的 p1、p2 各有自己的附加区域。
    result = []
    for row in records:
        ref = Path(row['reference'])
        sidecar = ref.with_suffix('.regions.json')
        result.append(dict(source=row['sourceSha256'],reference=digest(ref),
                           regions=digest(sidecar) if sidecar.is_file() else None))
    return result


def verify_sources(evidence,sources,*,pages=None):
    """新报告核对区域文件原字节。旧报告仅在原有手工框与当前逐项相同时兼容。"""
    if (not evidence or len(evidence)!=len(sources) or
            (pages is not None and len(pages)!=len(sources))):
        raise ValueError('Missing source fingerprints or different page count. Re-run QA.')
    for index,(entry,path) in enumerate(zip(evidence,sources,strict=True),1):
        ref = path.with_suffix('.png')
        if (path.suffix.lower()!='.svg' or entry.get('source')!=digest(path)
                or entry.get('reference')!=digest(ref)):
            raise ValueError(f'Page {index}: SVG or reference PNG differs from QA. Re-run QA.')
        sidecar = ref.with_suffix('.regions.json')
        present = sidecar.is_file()
        if 'regions' in entry:
            same = entry['regions']==(digest(sidecar) if present else None)
        else:
            # 早期 QA 没有附加文件摘要。禁止事后增删手工框、改顺序或换坐标。
            manual = ([c['box'] for c in pages[index-1]['checks'] if c['kind']=='manual']
                      if pages is not None else [])
            same = not manual and not present
            if manual and present:
                boxes = json.loads(sidecar.read_text(encoding='utf8'))
                same = boxes==manual and all(type(v) is int for box in boxes for v in box)
        if not same:
            raise ValueError(f'Page {index}: regions file differs from QA. Re-run QA.')


def verify_native(folder,step):
    """先验 QA 与清单，再验实际文件。改写清单也不能把另一份 PPT 绑定到原候选。"""
    number = step.get('round')
    if type(number) is not int or number<1:
        raise ValueError('Invalid native round')
    base = folder/f'round{number}'
    path = folder/'exports.json'
    inline = step.get('exportSha256')
    if path.exists() or path.is_symlink():
        if not path.is_file():
            raise ValueError('Invalid native exports.json. Re-run QA.')
        binding = json.loads(path.read_text(encoding='utf8'))
        if binding.get('qaSha256')!=digest(folder/'qa.json'):
            raise ValueError('Native file manifest differs from QA')
        hashes = binding.get('exports',{}).get(str(number),{})
        if inline is not None and inline!=hashes:
            raise ValueError('Conflicting inline and detached native exports. Re-run QA.')
    elif inline is not None:
        # 早期候选把摘要直接保存在轮次中。只有确实不存在独立清单时才允许回退。
        hashes = inline
    else:
        raise ValueError('Missing native exports.json. Re-run QA.')
    for kind in ('pdf','pptx'):
        expected = hashes.get(kind)
        if not expected or expected!=digest(base.with_suffix('.'+kind)):
            raise ValueError(f'Native {kind.upper()} differs from QA or is not bound. Re-run QA.')
    try:
        actual = deck_key(base.with_suffix('.pptx'))
    except zipfile.BadZipFile as exc:
        raise ValueError('Invalid native PPTX. Re-run QA.') from exc
    if step.get('candidateKey')!=actual:
        raise ValueError('Native PPTX candidateKey differs from QA. Re-run QA.')
