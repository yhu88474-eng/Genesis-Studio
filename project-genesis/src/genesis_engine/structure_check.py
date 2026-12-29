"""Read-only post-render verification helper (no model, no edits).
Usage: python -m genesis_engine.structure_check SPEC.json OUT.json
Returns actual figure stats from a full render and re-measures every declared
connection's part masks/gap; never moves coordinates. R16.2 followup: figure
visibility and per-part masks use the final composite (hide-one-figure
ablation), shared with scene_audit.visible_figure_view."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
from .core import render_gvl
from .preview_select import by_name, _group_mask, _nearest_gap
from .scene_audit import visible_figure_view


def check(spec):
    im, st = render_gvl(spec, return_part_masks=True, return_layer_alpha=True)
    figures = st.get('figures', [])
    W = float(spec.get('canvas', {}).get('width', 960)); H = float(spec.get('canvas', {}).get('height', 540))
    vrep = visible_figure_view(spec, im, st)
    vis_by_name = {}
    for e in vrep['entries']:
        for nm in e.get('names', []): vis_by_name[nm] = e
    conns = spec.get('connections') if isinstance(spec.get('connections'), list) else (spec.get('contacts') if isinstance(spec.get('contacts'), list) else [])
    by = by_name(spec); items = []
    for idx, c in enumerate(conns):
        it = {'index': idx}
        try:
            if not isinstance(c, dict): it['status'] = 'bad-entry'; items.append(it); continue
            a = str(c.get('a', '')); b = str(c.get('b', '')); la, lb = by.get(a), by.get(b)
            it.update(a=a, b=b)
            apart = c.get('aPart'); bpart = c.get('bPart')
            apart = str(apart) if apart is not None and str(apart) != '' else None
            bpart = str(bpart) if bpart is not None and str(bpart) != '' else None
            it['target_scope'] = {'a': apart or 'whole-group', 'b': bpart or 'whole-group'}
            A = vis_by_name.get(a); B = vis_by_name.get(b)
            if a == b:
                it['status'] = 'unknown-or-self-group'; items.append(it); continue
            # Prefer per-figure visible final-composite masks (works inside groups);
            # fall back to old top-level group measurements for compound targets.
            if A is not None or B is not None:
                if A is None or B is None:
                    it['status'] = 'unknown-or-self-group'; items.append(it); continue
                if not A.get('visible') or not B.get('visible'):
                    it.update(status='not-visible', visible={'a': bool(A.get('visible')), 'b': bool(B.get('visible'))},
                              visible_pixels={'a': A.get('visible_pixels'), 'b': B.get('visible_pixels')})
                    items.append(it); continue
                if not apart or not bpart:
                    it['status'] = 'no-part-specified'; items.append(it); continue
                ma = A['visible_parts'].get(apart); mb = B['visible_parts'].get(bpart)
                if ma is None or mb is None:
                    it['status'] = 'unknown-part-no-guess'; items.append(it); continue
                gap = _nearest_gap(np.asarray(ma) > .05, np.asarray(mb) > .05)
                if gap is None:
                    it['status'] = 'no-measurable-visible-silhouette'; items.append(it); continue
                mg = c.get('maxGap', max(2.0, min(W, H) * .008)); mg = float(mg) if isinstance(mg, (int, float)) else max(2.0, min(W, H) * .008)
                gap0, pa, pb = gap
                it.update(maxGap=round(mg, 2), measured_gap_px=round(gap0, 2), mask_px={'a': int((np.asarray(ma) > .05).sum()), 'b': int((np.asarray(mb) > .05).sum())},
                          connected=bool(gap0 <= mg), status=('measured-connected' if gap0 <= mg else 'measured-gap-exceeds'),
                          visibility='final-composite')
                if pa is not None: it['surface_points_px'] = [[int(pa[0]), int(pa[1])], [int(pb[0]), int(pb[1])]]
                items.append(it); continue
            if la is None or lb is None: it['status'] = 'unknown-or-self-group'; items.append(it); continue
            mg = c.get('maxGap', max(2.0, min(W, H) * .008)); mg = float(mg) if isinstance(mg, (int, float)) else max(2.0, min(W, H) * .008)
            ma = _group_mask(spec, la, apart); mb = _group_mask(spec, lb, bpart)
            if ma is None or mb is None: it['status'] = 'unknown-part-no-guess'; items.append(it); continue
            gap = _nearest_gap(ma, mb)
            if gap is None: it['status'] = 'no-measurable-silhouette'; items.append(it); continue
            gap0, pa, pb = gap
            it.update(maxGap=round(mg, 2), measured_gap_px=round(gap0, 2), mask_px={'a': int(ma.sum()), 'b': int(mb.sum())},
                      connected=bool(gap0 <= mg), status=('measured-connected' if gap0 <= mg else 'measured-gap-exceeds'))
            if pa is not None: it['surface_points_px'] = [[int(pa[0]), int(pa[1])], [int(pb[0]), int(pb[1])]]
        except Exception as e:
            it.update(status='error', error=str(e)[:240])
        items.append(it)
    people = {'visibleCount': vrep['visible_count'], 'totalFigures': len(vrep['entries']),
              'entries': [{'name': str(e.get('id') or e.get('name') or i), 'visible': bool(e['visible']),
                           'visible_pixels': e.get('visible_pixels'), 'visible_fraction': e.get('visible_fraction')} for i,e in enumerate(vrep['entries'])],
              'contact': vrep.get('contact')}
    return {'ok': True, 'figures': figures, 'figureCount': len(figures), 'connections': items,
            'hold_overlays': st.get('hold_overlays', []),
            'declared': len(conns), 'checked_at': None, 'finalPeople': people}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 2: raise SystemExit('usage: python -m genesis_engine.structure_check SPEC OUT')
    spec = json.loads(Path(a[0]).read_text())
    Path(a[1]).write_text(json.dumps(check(spec), ensure_ascii=False))


if __name__ == '__main__': main()
