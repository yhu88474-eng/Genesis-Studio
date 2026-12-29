"""Round7 tiny local preview candidate selector. No model calls.
Usage: python -m genesis_engine.preview_select SPEC.json OUT.json [MODEL.json]
Renders the original and a few generic structural candidates at low resolution,
checks visibility/bounds hard constraints first, and uses the small linear
quality ranker only when its win exceeds a confidence margin. Otherwise keeps
the original plan byte-identically.
"""
from __future__ import annotations
import copy, json, sys, math, re
from .mask_repair import repair_unresolved_masks, repair_plan_semantics, repair_anchor_masks, repair_figure_joint_units
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image
from .core import render_gvl
from .quality import load_model, image_features, image_score

MARGIN = 0.75

def group_layers(spec):
    return [l for l in spec.get('layers', []) if isinstance(l, dict) and l.get('type') == 'group']

def by_name(spec):
    return {str(l.get('name') or l.get('id') or ''): l for l in spec.get('layers', []) if isinstance(l, dict) and l.get('type') in ('group','figure') and (l.get('name') or l.get('id'))}

def _ordinary_wide_cover_violations(spec, stats):
    """Plain top-level wide layers that hide a much smaller earlier layer.
    Geometry/order only; no name/type whitelist or subject-specific rule."""
    ls = spec.get('layers', []) if isinstance(spec.get('layers'), list) else []
    lvs = stats.get('layer_visibility', []) or []
    out = []
    for o in lvs:
        try: oi = int(o.get('index'))
        except (TypeError, ValueError): continue
        if o.get('type') == 'group' or oi < 0 or oi >= len(ls): continue
        ob = o.get('bbox')
        if not ob or float(ob[2]) - float(ob[0]) < .80: continue
        ol = ls[oi] if isinstance(ls[oi], dict) else {}
        if ol.get('allowOccluded') is True: continue
        for f in lvs:
            try: fi = int(f.get('index'))
            except (TypeError, ValueError): continue
            if fi >= oi: continue
            if f.get('type') == 'group': continue
            if float(f.get('visible_ratio', 1)) >= .15: continue
            if int(f.get('initial_pixels', 0)) <= 0 or int(f.get('initial_pixels', 0)) >= int(o.get('initial_pixels', 0)): continue
            fb = f.get('bbox')
            if not fb: continue
            if not (fb[0] >= ob[0] - .01 and fb[2] <= ob[2] + .01 and fb[1] >= ob[1] - .01 and fb[3] <= ob[3] + .01): continue
            fl = ls[fi] if isinstance(ls[fi], dict) else {}
            if fl.get('allowOccluded') is True or fl.get('expectVisible') is False: continue
            code = 'masked-content-occluded:' + str(o.get('name'))
            if code not in out: out.append(code)
    return out

def _explicit_names(spec):
    return {str(d.get('name')) for d in (spec.get('compositionDirectives') or []) if isinstance(d, dict)}

def _contains_figure(layer):
    if not isinstance(layer, dict): return False
    if layer.get('type') == 'figure': return True
    if layer.get('type') == 'group': return any(_contains_figure(c) for c in (layer.get('layers') or []))
    return False


def _detached_shadow_hits(spec, stats):
    """Find plain detached wide dark SDF ellipses below a figure whose bbox is
    much wider than the figure and has a visible vertical gap from its bottom.
    Name-independent, geometry-only; manual GVL never calls select. Caller can
    protect explicit shadow language. Hiding is reversible."""
    ls = spec.get('layers', []) if isinstance(spec.get('layers'), list) else []
    lvs = stats.get('layer_visibility', []) or []
    anchors = []
    for lv in lvs:
        try: ai = int(lv.get('index'))
        except (TypeError, ValueError): continue
        if 0 <= ai < len(ls) and _contains_figure(ls[ai]): anchors.append(lv)
    if not anchors: return []
    explicit = _explicit_names(spec); out = []
    for lv in lvs:
        try: i = int(lv.get('index'))
        except (TypeError, ValueError): continue
        if i < 0 or i >= len(ls) or not isinstance(ls[i], dict): continue
        layer = ls[i]; bb = lv.get('bbox')
        if lv.get('type') != 'sdf' or not bb: continue
        expr = str(layer.get('sdf', '')).strip()
        # Only a single ellipse call whose arguments are numeric arithmetic.
        # Complex combinations (min(sd_ellipse(...),...), unions, etc.) are structural art, not a lone shadow ellipse.
        m = re.fullmatch(r'sd_ellipse(?:_rot)?\(\s*x\s*,\s*y\s*,[-+*/(). 0-9eE,]+', expr)
        if not (expr.endswith(')') and m is not None and expr.count('sd_ellipse') == 1): continue
        if layer.get('allowOccluded') is True or layer.get('locked') is True or layer.get('visible') is False: continue
        if str(layer.get('name') or layer.get('id') or '') in explicit: continue
        w = float(bb[2]) - float(bb[0]); hh = max(.001, float(bb[3]) - float(bb[1]))
        if w < .35 or w / hh < 2.0: continue
        fill = str(layer.get('fill', ''))
        try:
            c = fill.lstrip('#'); ca = 1.0
            if len(c) == 8: ca = int(c[6:8], 16) / 255.0; c = c[:6]
            if len(c) in (3, 4): c = ''.join(ch * 2 for ch in c[:3])
            lum = (0.2126*int(c[0:2],16) + 0.7152*int(c[2:4],16) + 0.0722*int(c[4:6],16)) / 255.0
        except Exception: continue
        eff_op = float(layer['opacity']) if 'opacity' in layer else float(layer.get('alpha', 1.0) if isinstance(layer.get('alpha'), (int, float)) else 1.0)
        if lum > .38 or ca * eff_op > .42: continue
        below = False
        for a in anchors:
            ab = a.get('bbox')
            if not ab: continue
            aw = float(ab[2]) - float(ab[0])
            if (float(bb[1]) >= float(ab[3]) + .02 and float(bb[0]) <= float(ab[2]) and float(bb[2]) >= float(ab[0]) and w >= aw * 1.2):
                below = True; break
        if below:
            out.append(i)
    return out


def candidate_detached_shadows(spec, stats, protect_shadow=False):
    if protect_shadow: return []
    out = []
    for i in _detached_shadow_hits(spec, stats):
        layer = spec.get('layers', [])[i]; nm = str(layer.get('name') or layer.get('id') or f'layer-{i}')
        cand = copy.deepcopy(spec); cand['layers'][i]['visible'] = False
        out.append({'name': 'unattached-shadow-off:' + nm, 'index': i, 'spec': cand})
    return out

def violations(spec, stats, protect_shadow=False):
    """Hard/structural checks: primary hidden, unrequested border cut, and
    designated visible masked content later covered. Ordinary occlusion without
    a named mask is normal and NOT a violation."""
    names = _explicit_names(spec); targets = by_name(spec); out = []
    for g in stats.get('groups', []):
        nm = str(g.get('name', '')); layer = targets.get(nm)
        target = layer.get('target') if isinstance(layer, dict) and isinstance(layer.get('target'), dict) else {}
        explicit = nm in names or target.get('explicit') is True or target.get('allowBleed') is True or (isinstance(layer, dict) and layer.get('allowBleed') is True)
        if g.get('priority') == 'primary' and g.get('visible_ratio', 1.0) < .60:
            out.append('primary-occluded:' + nm)
        # environments and explicitly requested bleeds may touch the frame
        if g.get('touches_border') and not g.get('has_clip') and not explicit and g.get('priority') != 'background' and isinstance(layer, dict) and layer.get('target'):
            out.append('unrequested-border:' + nm)
    for m in stats.get('masked_layers', []):
        # only named-mask / clip layers that are declared visible are checked;
        # plain object occlusion is allowed and not uniformly "brought forward".
        if m.get('expected_visible') and not m.get('allow_occluded') and m.get('visible_ratio', 1.0) < .15:
            out.append('masked-content-occluded:' + str(m.get('name')))
    for code in _ordinary_wide_cover_violations(spec, stats):
        if code not in out: out.append(code)
    if not protect_shadow:
        for i in _detached_shadow_hits(spec, stats):
            nm = str(spec.get('layers', [])[i].get('name') or spec.get('layers', [])[i].get('id') or f'layer-{i}')
            out.append('unattached-shadow:' + nm)
    return out

def candidate_frame(spec, stats):
    out = copy.deepcopy(spec); names = _explicit_names(spec); layers = by_name(out); changed = False
    for g in stats.get('groups', []):
        nm = str(g.get('name')); layer = layers.get(nm); bb = g.get('bbox')
        if layer is None or not bb or nm in names or g.get('has_clip') or g.get('priority') == 'background': continue
        t = layer.get('target')
        if not isinstance(t, dict) or t.get('explicit') is True or t.get('allowBleed') is True: continue
        x0, y0, x1, y1 = bb
        if not g.get('touches_border'): continue
        # A clipped bbox cannot tell how far the hidden extent goes; use the
        # unrotated target width (fraction) for conservative fitting instead.
        c = t.get('center') if isinstance(t.get('center'), list) and len(t.get('center')) == 2 else [(x0+x1)/2, (y0+y1)/2]
        wfrac = float(t.get('width')) if isinstance(t.get('width'), (int, float)) and float(t.get('width')) > 0 else max(x1-x0, y1-y0)
        half = min(.49, wfrac / 2)
        nc = [min(.975-half, max(.025+half, float(c[0]))), min(.975-half, max(.025+half, float(c[1])))]
        if abs(nc[0]-c[0]) < 1e-4 and abs(nc[1]-c[1]) < 1e-4: continue
        t['center'] = nc; changed = True
    return out if changed else None

def candidate_edge_environment(spec, stats):
    """Wide border environment group detached by a non-user target transform.
    Candidate removes only that group's target to restore its authored position.
    Explicit/locked/@{} targets and small ordinary objects are never touched."""
    names = _explicit_names(spec); out = []
    for lv in stats.get('layer_visibility', []):
        if lv.get('type') != 'group': continue
        try: i = int(lv.get('index'))
        except (TypeError, ValueError): continue
        ls = spec.get('layers', [])
        if i < 0 or i >= len(ls) or not isinstance(ls[i], dict): continue
        layer = ls[i]; t = layer.get('target')
        if layer.get('type') != 'group' or not isinstance(t, dict): continue
        nm = str(layer.get('name') or layer.get('id') or f'group-{i}')
        if nm in names or t.get('explicit') is True or t.get('locked') is True or t.get('allowBleed') is True or layer.get('allowBleed') is True: continue
        bb = lv.get('bbox')
        if not bb or (float(bb[2]) - float(bb[0])) < .80: continue
        if len(_edge_set(bb)) >= 4: continue
        cand = copy.deepcopy(spec); cand['layers'][i].pop('target', None)
        out.append({'name': 'edge-env-restore:' + nm, 'index': i, 'group': nm, 'spec': cand})
    # Top-level plain SDF half-planes with the interior sign inverted: two
    # consecutive full-width bands anchored to the same horizontal edge fill
    # the wrong side and cover a small earlier layer. Flip only the two scalar
    # SDF expressions; keep geometry, masks, clip, blend and names untouched.
    lv_by = {int(x.get('index')): x for x in stats.get('layer_visibility', []) if x.get('index') is not None}
    ls = spec.get('layers', []) if isinstance(spec.get('layers'), list) else []
    def _band_ok(v):
        if not v: return False
        bb = v.get('bbox')
        if not bb or float(bb[2]) - float(bb[0]) < .92: return False
        e = _edge_set(bb)
        if len(e) < 3 or (('top' in e) == ('bottom' in e)): return False
        return float(bb[3]) - float(bb[1]) >= .12
    bands = [i for i in range(len(ls)) if isinstance(ls[i], dict) and ls[i].get('type') == 'sdf' and _band_ok(lv_by.get(i))]
    # Not necessarily adjacent: a plain decorative layer (e.g. screen field)
    # may sit between the two bands. Pair consecutive band candidates only;
    # outcome acceptance must still prove an independent earlier layer recovered.
    for i, j in zip(bands, bands[1:]):
        a, b = ls[i], ls[j]; va, vb = lv_by.get(i), lv_by.get(j)
        ea, eb = _edge_set(va.get('bbox')), _edge_set(vb.get('bbox'))
        if ea != eb: continue
        if not isinstance(a.get('sdf'), str) or not isinstance(b.get('sdf'), str): continue
        if a.get('stroke') not in (None, 0, False, '0', '0.0', '') or b.get('stroke') not in (None, 0, False, '0', '0.0', ''): continue
        cand = copy.deepcopy(spec)
        for k in (i, j): cand['layers'][k]['sdf'] = '-(' + str(cand['layers'][k]['sdf']) + ')'
        nm = str(a.get('name') or a.get('id') or f'layer-{i}') + '+' + str(b.get('name') or b.get('id') or f'layer-{j}')
        out.append({'name': 'edge-env-restore:sdf-sign:' + nm, 'index': i, 'indices': [i, j],
                    'group': nm, 'kind': 'sdf-halfplane-sign-flip', 'spec': cand})
    return out


def _edge_set(bb):
    if not bb: return set()
    e = set()
    if float(bb[0]) <= .002: e.add('left')
    if float(bb[1]) <= .002: e.add('top')
    if float(bb[2]) >= .998: e.add('right')
    if float(bb[3]) >= .998: e.add('bottom')
    return e


def _edge_environment_outcome(before, after, index, ignore_indices=None):
    """Measured pass/fail: restored a border contact that was lost by the
    transform, AND exposed an independent top-level layer that was occluded."""
    bv = next((x for x in before.get('layer_visibility', []) if x.get('index') == index), None)
    av = next((x for x in after.get('layer_visibility', []) if x.get('index') == index), None)
    if av is None: return {'accepted': False, 'reason': 'missing-after-stats'}
    be = _edge_set(bv.get('bbox') if bv else None); ae = _edge_set(av.get('bbox'))
    if not ae: return {'accepted': False, 'reason': 'restored-not-at-border'}
    if not (ae - be): return {'accepted': False, 'reason': 'no-new-border-contact'}
    recovered = []
    skip = set(ignore_indices or ()) | {index}
    base_area = int(bv.get('initial_pixels', 0)) if bv else 0
    for b, a in zip(before.get('layer_visibility', []), after.get('layer_visibility', [])):
        if b.get('index') in skip: continue
        # 'focus' must genuinely be a smaller independent layer, not a full
        # background that merely became visible/brighter after the flip.
        if base_area > 0 and int(b.get('initial_pixels', 0)) >= int(base_area * .8): continue
        gain = int(a.get('visible_pixels', 0)) - int(b.get('visible_pixels', 0))
        if gain > 0 and b.get('visible_ratio', 1) < .25 and a.get('visible_ratio', 0) > b.get('visible_ratio', 0) + .08:
            recovered.append({'index': b.get('index'), 'name': b.get('name'), 'type': b.get('type'),
                              'before_visible': b.get('visible_pixels'), 'after_visible': a.get('visible_pixels'),
                              'before_ratio': b.get('visible_ratio'), 'after_ratio': a.get('visible_ratio'), 'gain_px': gain})
    return {'accepted': bool(recovered), 'reason': 'recovered-occluded-layer' if recovered else 'no-independent-recovery',
            'before_bbox': bv.get('bbox') if bv else None, 'after_bbox': av.get('bbox'),
            'edges_gained': sorted(ae - be), 'before_touches_border': bool(bv and bv.get('touches_border')),
            'after_touches_border': bool(av.get('touches_border')), 'recovered_layers': recovered}


def candidate_raise(spec, stats):
    # bring primary groups in front only if the preview shows them heavily occluded
    prim = {str(g.get('name')) for g in stats.get('groups', []) if g.get('priority') == 'primary' and g.get('visible_ratio', 1) < .70}
    if not prim: return None
    out = copy.deepcopy(spec); ls = out.get('layers', [])
    moved = [l for l in ls if isinstance(l, dict) and l.get('type') == 'group' and str(l.get('name') or l.get('id') or '') in prim]
    if not moved: return None
    # do not add a duplicate object: move the exact existing group layers
    out['layers'] = [l for l in ls if l not in moved] + moved
    return out

def candidate_calm(spec):
    # Narrow, validated action: remove additive grain only. Keep learnedCraft
    # (its unsharp has its own noise guard); do not globally strip detail.
    out = copy.deepcopy(spec)
    if not any(isinstance(p, dict) and p.get('type') == 'grain' and float(p.get('amount', 0) or 0) > 0 for p in out.get('post', [])):
        return None
    for p in out.get('post', []):
        if isinstance(p, dict) and p.get('type') == 'grain': p['amount'] = 0.0
    return out

def render_eval(spec):
    im, stats = render_gvl(spec, return_layer_visibility=True)
    return im, stats, image_features(im)

def _group_mask(spec, layer, part=None):
    """Actual post-transform alpha for a whole group/figure, or one child/joint.
    Part masks are captured inside the full-group transform (incl. center drift
    correction), never recomputed from only the selected child."""
    one = copy.deepcopy(spec)
    # Contact distances are in logical canvas pixels. Supersampling only raises
    # raster resolution; measure at ss=1 so maxGap stays logical pixels.
    if isinstance(one.get('canvas'), dict): one['canvas']['supersample'] = 1
    gcopy = copy.deepcopy(layer); gcopy.pop('groundShadow', None)
    one['layers'] = [gcopy]
    one['post'] = []
    # TRUE alpha, not RGB threshold: white/black background, black parts, style,
    # shadows and effects cannot change the silhouette.
    _pnames = [str(part)] if part is not None and str(part) != '' else None
    _, st = render_gvl(one, return_group_alpha=True, return_part_masks=True, return_layer_alpha=True, part_names=_pnames)
    if _pnames is not None:
        recs = st.get('_part_masks') or []
        for rec in recs:
            parts = (rec or {}).get('parts') or {}
            if str(part) in parts:
                return np.asarray(parts[str(part)]) > .05
        return None
    la = st.get('_layer_alpha') or []
    if la:
        return np.asarray(la[0]) > .05
    al = st.get('_group_alpha') or []
    return np.asarray(al[0]) > .05 if al else None

def _nearest_gap(ma, mb):
    """Return (gap_px, point_a_xy, point_b_xy) from a BFS on actual pixels.
    Both masks are the transformed group silhouettes at render resolution."""
    if ma.shape != mb.shape: raise ValueError('mask shape mismatch')
    if (ma & mb).any(): return 0.0, None, None
    h, w = ma.shape
    ys, xs = np.where(ma)
    if len(xs) == 0 or not mb.any(): return None
    dist = np.full((h, w), -1, dtype=np.int32); q = deque()
    for y, x in zip(ys.tolist(), xs.tolist()): dist[y, x] = 0; q.append((y, x))
    found = None
    while q:
        y, x = q.popleft()
        if mb[y, x]: found = (y, x); break
        d = dist[y, x] + 1
        for ny, nx in ((y-1,x),(y+1,x),(y,x-1),(y,x+1)):
            if 0 <= ny < h and 0 <= nx < w and dist[ny, nx] < 0:
                dist[ny, nx] = d; q.append((ny, nx))
    if found is None: return None
    by, bx = found; y, x = found
    while dist[y, x] > 0:  # walk one valid shortest path back to mask A
        d = dist[y, x] - 1
        for ny, nx in ((y-1,x),(y+1,x),(y,x-1),(y,x+1)):
            if 0 <= ny < h and 0 <= nx < w and dist[ny, nx] == d:
                y, x = ny, nx; break
    return math.hypot(x-bx, y-by), (x, y), (bx, by)

def repair_connections(spec):
    """Only explicit top-level `connections` are touched.  Measure after real
    group transforms; if gap exceeds maxGap, shift one group's target center by
    the bounded nearest-point vector (NEVER reorder layers, never lift a
    background/foreground, never move an @{} explicit target).  Unknown names,
    locked/locked conflicts and no-target cases are recorded, not guessed."""
    # Canonical top-level field is `connections`; accept the prompt's former
    # short alias `contacts` as a compatibility alias (never both ambiguous).
    connections = spec.get('connections')
    if not isinstance(connections, list): connections = spec.get('contacts')
    report = {'declared': len(connections) if isinstance(connections, list) else 0, 'considered': 0, 'applied': False, 'items': [],
              'read_from': 'connections' if isinstance(spec.get('connections'), list) else ('contacts' if isinstance(spec.get('contacts'), list) else None)}
    if not isinstance(connections, list) or not connections: return spec, report
    out = copy.deepcopy(spec); W = float(out['canvas']['width']); H = float(out['canvas']['height'])
    explicit = _explicit_names(out)
    for idx, c in enumerate(connections):
        item = {'index': idx}
        try:
            if not isinstance(c, dict): item.update(status='bad-entry'); report['items'].append(item); continue
            a = str(c.get('a', '')); b = str(c.get('b', '')); item.update(a=a, b=b)
            layers = by_name(out); la, lb = layers.get(a), layers.get(b)
            if a == b or la is None or lb is None: item.update(status='unknown-or-self-group'); report['items'].append(item); continue
            report['considered'] += 1
            maxgap = c.get('maxGap', max(2.0, min(W, H)*.008)); maxgap = float(maxgap) if isinstance(maxgap, (int, float)) else max(2.0, min(W,H)*.008)
            tf = c.get('move'); ta = la.get('target') if la.get('type') == 'group' and isinstance(la.get('target'), dict) else None; tb = lb.get('target') if lb.get('type') == 'group' and isinstance(lb.get('target'), dict) else None
            lockedA = a in explicit or (isinstance(ta, dict) and (ta.get('explicit') is True or ta.get('locked') is True))
            lockedB = b in explicit or (isinstance(tb, dict) and (tb.get('explicit') is True or tb.get('locked') is True))
            apart = c.get('aPart'); bpart = c.get('bPart')
            apart = str(apart) if apart is not None and str(apart) != '' else None
            bpart = str(bpart) if bpart is not None and str(bpart) != '' else None
            item['target_scope'] = {'a': apart or 'whole-group', 'b': bpart or 'whole-group'}
            ma = _group_mask(out, la, apart); mb = _group_mask(out, lb, bpart)
            if ma is None or mb is None:
                item.update(status='unknown-part-no-guess', missing_part=('a:'+str(apart) if ma is None else 'b:'+str(bpart))); report['items'].append(item); continue
            gap = _nearest_gap(ma, mb)
            if gap is None: item.update(status='no-measurable-silhouette'); report['items'].append(item); continue
            gap0, pa, pb = gap; item['before_gap_px'] = round(gap0, 2); item['maxGap'] = round(maxgap, 2)
            if pa is not None: item['surface_points_px'] = [[int(pa[0]), int(pa[1])], [int(pb[0]), int(pb[1])]]
            if gap0 <= maxgap: item.update(status='already-connected'); report['items'].append(item); continue
            if lockedA and lockedB: item.update(status='conflict-both-explicit-keep'); report['items'].append(item); continue
            if tf not in ('a','b'): tf = None
            if tf == 'a' and lockedA:
                if lockedB: item.update(status='conflict-both-explicit-keep', requested_move=tf); report['items'].append(item); continue
                move = 'b'; item['requested_move_was_locked'] = True
            elif tf == 'b' and lockedB:
                if lockedA: item.update(status='conflict-both-explicit-keep', requested_move=tf); report['items'].append(item); continue
                move = 'a'; item['requested_move_was_locked'] = True
            elif tf in ('a','b'): move = tf
            elif lockedA: move = 'b'
            elif lockedB: move = 'a'
            else: move = 'a' if ma.sum() <= mb.sum() else 'b'
            if tf is not None: item['requested_move'] = tf
            mover = la if move == 'a' else lb
            target = mover.get('target') if mover.get('type') == 'group' else None
            if not isinstance(target, dict) or not isinstance(target.get('center'), list) or len(target.get('center')) != 2:
                item.update(status='no-target-no-guess'); report['items'].append(item); continue
            if gap0 <= 0 or pa is None or pb is None: item.update(status='already-connected'); report['items'].append(item); continue
            limit = 0.08 * min(W, H); step = min(gap0 - maxgap*0.5, limit)
            dx, dy = (pa[0]-pb[0]), (pa[1]-pb[1])
            if move == 'a': dx, dy = -dx, -dy
            norm = math.hypot(dx, dy) or 1.0
            dx, dy = dx / norm * step, dy / norm * step
            target['center'] = [float(target['center'][0]) + dx / W, float(target['center'][1]) + dy / H]
            # re-measure after movement (actual raster, not declared target)
            ma2 = _group_mask(out, la, apart); mb2 = _group_mask(out, lb, bpart); g2 = _nearest_gap(ma2, mb2)
            after = g2[0] if g2 is not None else None
            item.update(status='aligned' if after is not None and after <= maxgap else ('bounded-partial' if step < gap0 - maxgap else 'unresolved'),
                        moved=move, moved_group=(a if move=='a' else b), shift_px=[round(dx,2), round(dy,2)], after_gap_px=(None if after is None else round(after,2)),
                        bounded=(step < gap0 - maxgap))
            report['applied'] = True
        except Exception as e:
            item.update(status='error', error=str(e)[:180])
        report['items'].append(item)
    return out, report

def select(spec, model_path, protect_shadow=False):
    mean, std, w = load_model(model_path)
    incoming = copy.deepcopy(spec)
    # R16.2: normalize clearly pixel-unit figure joints before sun-occlusion/contact logic.
    spec, unit_report = repair_figure_joint_units(spec)
    # R14.1: model-plan-only semantic cleanup + unresolved mask repair. Manual GVL stays strict.
    spec, sem_report = repair_plan_semantics(spec)
    spec, anchor_report = repair_anchor_masks(spec)
    spec_mask, mask_report = repair_unresolved_masks(spec)
    spec = spec_mask
    mask_report = dict(mask_report); mask_report['semanticCleanup']=sem_report; mask_report['anchorMasks']=anchor_report; mask_report['figureJointUnits']=unit_report
    if sem_report.get('applied') or anchor_report.get('applied') or unit_report.get('applied'): mask_report['applied']=True
    spec2, conn_report = repair_connections(spec)
    spec = spec2
    im0, st0, f0 = render_eval(spec); s0 = float(((f0 - mean) / (std + 1e-6)) @ w)
    cands = [('original', spec, st0, f0, s0)]
    trial = [('frame', candidate_frame(spec, st0)), ('raise', candidate_raise(spec, st0)), ('calm', candidate_calm(spec))]
    edge_trials = candidate_edge_environment(spec, st0)
    for e in edge_trials: trial.append((e['name'], e['spec']))
    for e in candidate_detached_shadows(spec, st0, protect_shadow):
        trial.append((e['name'], e['spec']))
    for name, c in trial:
        if c is None: continue
        try:
            im, st, f = render_eval(c); s = float(((f - mean) / (std + 1e-6)) @ w)
            cands.append((name, c, st, f, s))
        except Exception as e:  # a malformed candidate is discarded, original remains
            cands.append((name, None, {}, None, None))
    report_c = []
    for name, c, st, f, s in cands:
        report_c.append({'name': name, 'score': None if s is None else round(float(s), 4), 'violations': violations(spec if c is None else c, st, protect_shadow) if c is not None else ['candidate-error'],
                         'group_stats': st.get('groups', [])})
    base_v = violations(spec, st0, protect_shadow)
    valid = [x for x in cands if x[1] is not None]
    edge_reports = []
    for e in edge_trials:
        hit = next((x for x in cands if x[0] == e['name']), None)
        if hit is None or hit[1] is None:
            edge_reports.append({'candidate': e['name'], 'group': e['group'], 'accepted': False, 'reason': 'candidate-error'}); continue
        out = _edge_environment_outcome(st0, hit[2], e['index'], e.get('indices'))
        out.update({'candidate': e['name'], 'group': e['group'], 'index': e['index'], 'candidate_indices': e.get('indices') or [e['index']]})
        out['violations_before'] = len(base_v); out['violations_after'] = len(violations(hit[1], hit[2]))
        edge_reports.append(out)
    # 1) hard constraints first. If original violates, only a candidate with a
    # STRICTLY smaller violation count may replace it. A hard-valid candidate is
    # never replaced by a quality-margin candidate with more violations.
    if len(base_v) > 0:
        minv = min(len(violations(x[1], x[2], protect_shadow)) for x in valid)
        if minv < len(base_v):
            pool = [x for x in valid if len(violations(x[1], x[2], protect_shadow)) == minv]
            chosen = max(pool, key=lambda x: x[4]); reason = 'hard-constraint'
        else:
            chosen = valid[0]; reason = 'constraint-unresolved-keep-original'
    else:
        # 2) quality model only in its validated narrow role: removing grain /
        # disabling over-sharpening ('calm'), on a hard-valid candidate with
        # zero extra violations. Other candidates are never chosen by score.
        allowed = [x for x in valid if x[0] == 'original' or (x[0] == 'calm' and len(violations(x[1], x[2], protect_shadow)) <= len(base_v))]
        best = max(allowed, key=lambda x: x[4])
        if best[0] != 'original' and best[4] > s0 + MARGIN:
            chosen = best; reason = 'quality-margin-calm-noise-only'
        else:
            chosen = valid[0]; reason = 'low-confidence-keep-original'
    # Generic visual-feedback candidate: accept only after a re-render proves it
    # both restored the authored border position and exposed a genuinely hidden
    # independent layer, without increasing structural violation count.
    edge_ok = [e for e in edge_reports if e.get('accepted') and e.get('violations_after', 99) <= len(base_v)]
    if edge_ok:
        chosen_now_v = len(violations(chosen[1], chosen[2], protect_shadow)) if chosen[1] is not None and chosen[2] else 99
        best_edge = max(edge_ok, key=lambda e: sum(x.get('gain_px', 0) for x in e.get('recovered_layers', [])))
        if best_edge.get('violations_after', 99) <= chosen_now_v:
            hit = next(x for x in cands if x[0] == best_edge['candidate'] and x[1] is not None)
            chosen = hit; reason = 'edge-environment-restore'
    for e in edge_reports: e['selected'] = (e.get('candidate') == chosen[0])
    chosen_name = chosen[0]
    if conn_report.get('applied') and chosen_name == 'original':
        chosen_name = 'connections'; reason = 'connection-bounded-align' if reason == 'low-confidence-keep-original' else reason
    if mask_report.get('applied') and chosen_name == 'original':
        chosen_name = 'mask-repair'; reason = 'mask-semantic-repair'
    changed = chosen[0] != 'original' or conn_report.get('applied', False) or mask_report.get('applied', False)
    return {'ok': True, 'changed': changed, 'selected': ('original' if not changed else chosen_name), 'reason': reason, 'margin': MARGIN,
            'candidate_scores': {r['name']: r['score'] for r in report_c},
            'violations': report_c[0]['violations'] if report_c else [],
            'candidates': report_c, 'selected_spec': chosen[1], 'original_spec': incoming,
            'figureReports': (chosen[2] or st0 or {}).get('figures', []),
            'edgeEnvironmentRepairs': edge_reports,
            'connectionRepairs': conn_report, 'maskRepairs': mask_report}

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2: raise SystemExit('usage: python -m genesis_engine.preview_select SPEC OUT [MODEL]')
    spec = json.loads(Path(argv[0]).read_text()); model = argv[2] if len(argv) > 2 else 'project-genesis/data/round7_quality_model.json'
    try:
        protect = len(argv) > 3 and argv[3] == 'protect-shadow'
        res = select(spec, model, protect_shadow=protect)
    except Exception as e:
        res = {'ok': False, 'changed': False, 'selected': 'original', 'reason': 'selector-error', 'error': str(e), 'selected_spec': spec}
    Path(argv[1]).write_text(json.dumps(res, ensure_ascii=False))
    if not res.get('ok'): sys.exit(2)

if __name__ == '__main__': main()
