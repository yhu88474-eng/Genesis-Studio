"""Round10 OpenRaster (.ora) layered-painting export for Genesis.
CLI: python -m genesis_engine.ora_export SPEC.json OUT.ora [MERGED.png]
Each top-level GVL layer becomes an RGBA layer (engine alpha; topmost in stack.xml first).
Only local numpy/Pillow/zip/xml, no model, no network. Unsupported blend layers are recorded.
"""
from __future__ import annotations
import copy, io, json, sys, zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image
import numpy as np
from .core import render_gvl


def _layer_rgba(spec, layer, W, H):
    probe = copy.deepcopy(spec)
    probe['canvas']['background'] = '#000000'; probe['canvas']['supersample'] = 1
    probe['layers'] = [copy.deepcopy(layer)]
    for k in ('post', 'art', 'learnedCraft', 'composition', 'fit'):
        probe.pop(k, None)
    im, st = render_gvl(probe, return_layer_alpha=True)
    alpha = st.get('_layer_alpha') or []
    a = np.asarray(alpha[0], dtype=np.float64) if alpha else np.zeros((H, W), dtype=np.float64)
    prem = np.asarray(im, dtype=np.float64) / 255.0
    rgb = np.divide(prem, np.maximum(a[..., None], 1e-9))
    rgb = np.where(a[..., None] > 1e-9, rgb, 0.0)
    return np.uint8(np.clip(rgb, 0, 1) * 255 + .5), np.uint8(np.clip(a, 0, 1) * 255 + .5)


def build_ora(spec, merged_png=None):
    W = int(spec['canvas']['width']); H = int(spec['canvas']['height'])
    layers = [l for l in spec.get('layers', []) if isinstance(l, dict) and l.get('visible', True) is not False and l.get('hidden') is not True]
    warnings = []
    items = []  # bottom-to-top PNGs + names
    # page background as an explicit bottom layer (opaque; alpha from canvas background if specified)
    bg = np.array([int(bool(spec['canvas'].get('background','#000000')[i:i+2]),16) if False else 0 for i in range(0)])
    try:
        from .color import parse_color_rgba
        c = parse_color_rgba(spec['canvas'].get('background', '#000000'), spec.get('palette', {}))
        br, ba = np.uint8(np.clip(c[:3],0,1)*255+.5), int(round(float(c[3])*255))
        bgim = Image.new('RGBA', (W, H), tuple(int(x) for x in br) + (ba,))
    except Exception:
        bgim = Image.new('RGBA', (W, H), (0,0,0,255))
        warnings.append('canvas background fallback')
    items.append(('background', bgim))
    for i, lay in enumerate(layers):
        name = str(lay.get('name') or lay.get('id') or f'layer {i+1}')
        if str(lay.get('blend','normal')) != 'normal': warnings.append(f'layer {name}: blend {lay.get("blend")} approximate in isolated export')
        try:
            rgb, a = _layer_rgba(spec, lay, W, H)
            arr = np.dstack([rgb, a]); im = Image.fromarray(arr, 'RGBA'); items.append((name, im))
        except Exception as exc:
            warnings.append(f'layer {name}: skipped ({str(exc)[:120]})')
    if merged_png is not None:
        m = Image.open(io.BytesIO(merged_png)).convert('RGBA')
    else:
        im, _ = render_gvl(spec); m = Image.fromarray(np.asarray(im), 'RGB').convert('RGBA')
    # OpenRaster stack: topmost first, while items list is bottom-to-top.
    top_first = list(reversed(items))
    stack = ''.join(f'<layer name="{escape(n, {chr(34): "&quot;"})}" src="data/layer_{idx:03d}.png" x="0" y="0" opacity="1.0" visibility="visible" composite-op="svg:src-over"/>' for idx,(n,_) in enumerate(top_first,1))
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<image version="0.0.1" w="{W}" h="{H}" name="Genesis composition">\n'
           f' <stack>{stack}</stack>\n</image>\n')
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w') as z:
        z.writestr(zipfile.ZipInfo('mimetype'), 'image/openraster', compress_type=zipfile.ZIP_STORED)
        z.writestr('stack.xml', xml, compress_type=zipfile.ZIP_DEFLATED)
        for idx,(_,im) in enumerate(top_first,1):
            b=io.BytesIO(); im.save(b, 'PNG', optimize=False); z.writestr(f'data/layer_{idx:03d}.png', b.getvalue(), compress_type=zipfile.ZIP_DEFLATED)
        mb=io.BytesIO(); m.save(mb,'PNG'); z.writestr('mergedimage.png', mb.getvalue(), compress_type=zipfile.ZIP_DEFLATED)
        th=m.copy(); th.thumbnail((256,256)); tb=io.BytesIO(); th.save(tb,'PNG'); z.writestr('Thumbnails/thumbnail.png', tb.getvalue(), compress_type=zipfile.ZIP_DEFLATED)
    return bio.getvalue(), {'width':W,'height':H,'layers':[n for n,_ in top_first],'warnings':warnings}


def write_ora(spec_path, out_path, merged_path=None):
    spec=json.loads(Path(spec_path).read_text()); merged=Path(merged_path).read_bytes() if merged_path else None
    data,info=build_ora(spec, merged); Path(out_path).write_bytes(data); print(json.dumps(info,ensure_ascii=False)); return info


def main(argv=None):
    a=list(sys.argv[1:] if argv is None else argv)
    if len(a)<2: raise SystemExit('usage: python -m genesis_engine.ora_export SPEC OUT [MERGED_PNG]')
    write_ora(a[0],a[1],a[2] if len(a)>2 else None)

if __name__=='__main__': main()
