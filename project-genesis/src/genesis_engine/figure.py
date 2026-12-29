"""Round10 local human figure rig (no Blender installed; pure numpy fallback).
A `figure` GVL layer takes switchable normalized joints/IK targets and draws a
volumetric stylised body from capsules/ellipses.  It reports COM, head units,
IK reach and optional support-polygon containment.  No object or style is
hard-coded; pose data is caller-supplied and generic.
"""
from __future__ import annotations

from .lexicon import ZH
import math
import numpy as np
from .color import parse_color_rgba


def _cov_capsule(xx, yy, a, b, r, aa=1.0):
    ax, ay = a; bx, by = b; vx, vy = bx-ax, by-ay; L2 = vx*vx + vy*vy
    if L2 < 1e-12:
        d = np.hypot(xx-ax, yy-ay)
    else:
        t = np.clip(((xx-ax)*vx + (yy-ay)*vy) / L2, 0.0, 1.0)
        d = np.hypot(xx - (ax + t*vx), yy - (ay + t*vy))
    return np.clip(0.5 - (d - r) / max(aa, 1e-6), 0.0, 1.0)


def _cov_capsule_taper(xx, yy, a, b, r0, r1, aa=1.0):
    ax, ay = a; bx, by = b; vx, vy = bx-ax, by-ay; L2 = vx*vx + vy*vy
    if L2 < 1e-12:
        d = np.hypot(xx-ax, yy-ay); r = max(r0, r1)
    else:
        t = np.clip(((xx-ax)*vx + (yy-ay)*vy) / L2, 0.0, 1.0)
        d = np.hypot(xx - (ax + t*vx), yy - (ay + t*vy)); r = r0 + (r1-r0)*t
    return np.clip(0.5 - (d - r) / max(aa, 1e-6), 0.0, 1.0)


def _cov_ellipse(xx, yy, cx, cy, rx, ry, aa=1.0):
    q = np.sqrt(((xx-cx)/max(rx, 1e-6))**2 + ((yy-cy)/max(ry, 1e-6))**2)
    return np.clip(0.5 - (q - 1.0) * min(rx, ry) / max(aa, 1e-6), 0.0, 1.0)


def _inside_poly(poly, pt):
    x, y = pt; inside = False; n = len(poly)
    if n < 3: return False
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i+1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2-x1)*(y-y1)/(y2-y1+1e-15)+x1):
            inside = not inside
    return inside


def _solve_two_bone(root, target, l1, l2, bend=1.0):
    rx, ry = root; tx, ty = target; dx, dy = tx-rx, ty-ry
    d = math.hypot(dx, dy)
    dmax = l1 + l2; dmin = abs(l1 - l2); original_d = d
    if d < 1e-9:
        # Zero-length target direction is ambiguous.  With unequal bones the
        # unreachable inner gap |l1-l2| must be preserved and reported as clamped.
        ux, uy = 1.0, 0.0; d_cl = dmin
    else:
        ux, uy = dx/d, dy/d; d_cl = max(dmin, min(dmax, d))
    # if unreachable, pull the target endpoint to the closest reachable point
    end = (rx + ux*d_cl, ry + uy*d_cl)
    a = (l1*l1 - l2*l2 + d_cl*d_cl) / (2*d_cl) if d_cl > 1e-9 else l1
    h = math.sqrt(max(0.0, l1*l1 - a*a))
    # positive bend is screen clockwise; bend=0 picks default sign 1
    sign = 1.0 if (bend is None or bend >= 0) else -1.0
    mid = (rx + ux*a - uy*h*sign, ry + uy*a + ux*h*sign)
    ok = d <= dmax + 1e-9 and d >= dmin - 1e-9
    return mid, end, {'reachable': bool(ok), 'requested_distance_m': None, 'distance_norm': round(original_d, 5),
                      'clamped_end': (not ok), 'root': [round(rx,5), round(ry,5)], 'target': [round(tx,5), round(ty,5)]}


def _colors(spec, palette=None):
    raw = spec.get('colors') if isinstance(spec.get('colors'), dict) else {}
    out = {}
    for k, default in {'skin':'#d6a27f','shirt':'#365e76','pants':'#283746','hair':'#18191d','shoe':'#17191c','belt':'#5b4636'}.items():
        c = parse_color_rgba(raw.get(k, default), palette or {})
        out[k] = (c[:3].astype(float), float(c[3]))
    return out


def _pose(spec, ctx):
    """Merge inline defaults with a named/top-level pose; pose entries override."""
    base = {}
    for k in ('joints','ik','radii','colors','facing','support','hold'):
        if k in spec: base[k] = spec[k]
        if isinstance(base.get(k), dict): base[k] = dict(base[k])
        if isinstance(base.get(k), list): base[k] = list(base[k])
    pose_ref = spec.get('pose')
    poses = ctx.spec.get('poses') if isinstance(ctx.spec.get('poses'), dict) else {}
    p = None
    if isinstance(pose_ref, str) and isinstance(poses.get(pose_ref), dict): p = poses[pose_ref]
    elif isinstance(pose_ref, dict): p = pose_ref
    if p is not None:
        for k in ('joints','ik','radii','colors','facing','support','hold'):
            if k not in p: continue
            if k in ('joints','radii','colors'):
                base[k] = {**(base.get(k) or {}), **(p.get(k) or {})}
            else:
                base[k] = p[k]
    if not isinstance(base.get('joints'), dict): base['joints'] = {}
    return base


def _render_figure_layer_2d(spec, ctx):
    """GVL handler. Returns (straight_rgb, alpha, blend). No image/file I/O."""
    base = _pose(spec, ctx); joints = {str(k): [float(v[0]), float(v[1])] for k, v in base.get('joints', {}).items() if isinstance(v, (list, tuple)) and len(v) >= 2}
    W, H = ctx.width, ctx.height
    # normalized (u,v) -> raster pixel coords
    P = {k: (v[0]*W, v[1]*H) for k, v in joints.items()}
    radii_raw = base.get('radii') if isinstance(base.get('radii'), dict) else {}
    ik_reports = []
    lengths = base.get('lengths') if isinstance(base.get('lengths'), dict) else {}
    # Two-bone IK: explicit root/joint/end (elbow/knee solved) or root->target.
    for req in (base.get('ik') or []):
        try:
            if not isinstance(req, dict): continue
            root, joint, end = str(req.get('root')), str(req.get('joint')), str(req.get('end'))
            if root not in P or end not in P: continue
            default_pair = [float(x)*H for x in (req.get('lengths') or [.16, .14])]
            # lengths are in canvas-height units; use pixels for geometry
            target = req.get('target')
            tgt = (float(target[0])*W, float(target[1])*H) if isinstance(target, (list, tuple)) and len(target)>=2 else P[end]
            mid, actual, rep = _solve_two_bone(P[root], tgt, float(default_pair[0]), float(default_pair[1]), req.get('bend', 1))
            P[joint] = mid; P[end] = actual
            rep.update({'joint': joint, 'root': root, 'end': end, 'bend': req.get('bend', 1)}); ik_reports.append(rep)
        except Exception as exc:  # malformed IK is a layer error, no silent fallback
            raise ValueError(f'bad ik entry: {exc}') from exc
    # Clamp oversized radii relative to the figure's actual joint span.  Keep
    # the input joints/pose untouched; drawing and part masks both call rad(),
    # so contact measurements match the visible shape.
    _ys = [pt[1] for pt in P.values()]
    _span = (max(_ys) - min(_ys)) if _ys else H * .5
    _span = max(_span, H * .05)
    _limit = {'head':.100, 'neck':.045, 'chest':.140, 'pelvis':.125, 'shoulder':.105, 'hip':.100,
              'trapezius':.075, 'upper_arm':.085, 'forearm':.075, 'thigh':.110, 'shin':.085,
              'hand':.060, 'foot':.075, 'belt':.025, 'part':.060}
    _clipped = set()
    def rad(name, default=.03):
        v = float(radii_raw.get(name, default)) * H
        v = max(0.0, v)
        lim = _limit.get(name, .07) * _span
        if v > lim: _clipped.add(name); v = lim
        return v
    if getattr(ctx, '_capture_parts', False):
        wanted = getattr(ctx, '_part_filter', None)
        def want(n): return wanted is None or n in wanted
        pm = {}
        for nm, pt in P.items():
            if not want(nm): continue
            if nm == 'head':
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('head', .055)*.88, rad('head', .055))
            elif nm.startswith('shoulder'):
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('shoulder', .056), rad('shoulder', .056))
            elif nm.startswith('wrist') or nm.startswith('hand'):
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('hand', .022)*1.1, rad('hand', .022)*1.3)
            elif nm.startswith('elbow'):
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('forearm', .028), rad('forearm', .028))
            elif nm.startswith('knee'):
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('shin', .038), rad('shin', .038))
            elif nm.startswith('ankle') or nm.startswith('foot'):
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('foot', .035), rad('foot', .035))
            else:
                cov = _cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('part', .03), rad('part', .03))
            pm[nm] = np.clip(cov, 0, 1)
        for side in ('l','r'):
            if want(f'hand_{side}') and f'wrist_{side}' in P:
                pt = P[f'wrist_{side}']
                pm[f'hand_{side}'] = np.clip(_cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('hand', .022)*1.1, rad('hand', .022)*1.3),0,1)
            if want(f'foot_{side}') and f'ankle_{side}' in P:
                pt = P[f'ankle_{side}']
                pm[f'foot_{side}'] = np.clip(_cov_ellipse(ctx.xx, ctx.yy, pt[0], pt[1], rad('foot', .035), rad('foot', .035)),0,1)
            for a,b,rname,nm in ((f'shoulder_{side}',f'elbow_{side}','upper_arm',f'upper_arm_{side}'),(f'elbow_{side}',f'wrist_{side}','forearm',f'forearm_{side}'),(f'hip_{side}',f'knee_{side}','thigh',f'thigh_{side}'),(f'knee_{side}',f'ankle_{side}','shin',f'shin_{side}')):
                if want(nm) and a in P and b in P:
                    _f={'upper_arm':(1.05,.88),'forearm':(1.05,.80),'thigh':(1.06,.82),'shin':(1.03,.76)}.get(rname,(1.0,1.0))
                    pm[nm] = _cov_capsule_taper(ctx.xx,ctx.yy,P[a],P[b],rad(rname,.03)*_f[0],rad(rname,.03)*_f[1])
        ctx.part_masks.append({'kind':'figure','name':str(spec.get('id', spec.get('name','figure-0'))), 'parts':pm})
    # optional support polygon; COM computed from a simple body-segment model.
    def mid(a,b): return ((P[a][0]+P[b][0])/2.0, (P[a][1]+P[b][1])/2.0)
    samples = []
    def addat(name, w):
        if name in P: samples.append((w, P[name]))
    addat('head', .08); addat('neck', .01); addat('chest', .26); addat('pelvis', .20)
    for side in ('l','r'):
        for a,b,w in ((f'shoulder_{side}',f'elbow_{side}',.03),(f'elbow_{side}',f'wrist_{side}',.02)):
            if a in P and b in P: samples.append((w, mid(a,b)))
        if f'wrist_{side}' in P: samples.append((.01, P[f'wrist_{side}']))
        for a,b,w in ((f'hip_{side}',f'knee_{side}',.08),(f'knee_{side}',f'ankle_{side}',.05)):
            if a in P and b in P: samples.append((w, mid(a,b)))
        if f'ankle_{side}' in P: samples.append((.03, P[f'ankle_{side}']))
    totalw = sum(w for w,_ in samples) or 1.0
    com_px = (sum(w*p[0] for w,p in samples)/totalw, sum(w*p[1] for w,p in samples)/totalw)
    com = [round(com_px[0]/W,5), round(com_px[1]/H,5)]
    support = base.get('support')
    support_ok = None
    if isinstance(support, list) and len(support) >= 2:
        # side-view balance: COM must project within the horizontal support span.
        xs = [float(pt[0])*W for pt in support if isinstance(pt,(list,tuple)) and len(pt)>=2]
        if xs: support_ok = bool(min(xs) <= com_px[0] <= max(xs))
    # drawing order: back-side limbs (opposite facing), torso, front legs/arms, head
    fraw = str(base.get('facing','right')).lower()
    facing = (
        'back' if fraw in ('back', 'away', *ZH['figure']['back'])
        else 'left' if fraw in ('left', 'l', *ZH['figure']['left']) else 'right'
    )
    back = 'r' if facing == 'left' else 'l'; front = 'l' if facing == 'left' else 'r'
    # color buffer premultiplied by accumulated alpha
    prem = np.zeros((H,W,3), dtype=np.float64); acc = np.zeros((H,W), dtype=np.float64)
    colors = _colors(base, getattr(ctx, 'palette', None))
    # Blender backend (optional) consumes only this numeric geometry snapshot,
    # after the same IK/radius limits as the local fallback. No callable data.
    _gdefs = {'head':.055,'neck':.024,'chest':.075,'pelvis':.07,'shoulder':.056,'hip':.052,
              'trapezius':.038,'upper_arm':.03,'forearm':.028,'thigh':.05,'shin':.038,
              'hand':.022,'foot':.035,'belt':.012,'part':.03}
    ctx._last_figure_geometry = {
        'figure_id': str(spec.get('id', spec.get('name', 'figure'))),
        'joints': {k: [round(float(v[0]) / W, 6), round(float(v[1]) / H, 6)] for k, v in P.items()},
        'radii': {k: round(rad(k, d) / H, 6) for k, d in _gdefs.items()},
        'facing': facing,
        'colors': {k: {'rgb': [float(x) for x in c[0]], 'alpha': float(c[1])} for k, c in colors.items()},
        'span': round(float(_span) / H, 6),
        'hold': base.get('hold') if isinstance(base.get('hold'), dict) else None,
        'hold_fit': spec.get('paintHoldFit') is True,
        'hold_force': spec.get('paintHoldForce') is True,
    }
    xx = ctx.xx; yy = ctx.yy

    def put(cov, name, alpha=1.0, color_name=None):
        nonlocal prem, acc
        rgb, ca = colors[color_name or name] if (color_name or name) in colors else colors['skin']
        a = np.clip(cov * float(alpha) * float(ca), 0.0, 1.0)
        prem = rgb[None,None,:] * a[...,None] + prem * (1.0-a[...,None])
        acc = a + acc * (1.0-a)

    def limb(a,b,rname,ca=None):
        if a in P and b in P:
            fac={'upper_arm':(1.05,.88),'forearm':(1.05,.80),'thigh':(1.06,.82),'shin':(1.03,.76)}.get(rname,(1.0,1.0))
            put(_cov_capsule_taper(xx,yy,P[a],P[b],rad(rname,.03)*fac[0],rad(rname,.03)*fac[1]), rname, 1.0, ca)
    def hand(wrist, elbow, color_name='skin'):
        if wrist not in P: return
        wx,wy=P[wrist]; ex,ey=P[elbow] if elbow in P else (wx-10,wy+10); dx,dy=wx-ex,wy-ey; nn=math.hypot(dx,dy) or 1.0; ux,uy=dx/nn,dy/nn; px_,py_=-uy,ux
        r=rad('hand',.022)
        put(_cov_capsule_taper(xx,yy,(wx,wy),(wx+ux*r*1.1,wy+uy*r*1.1),r*.95,r*.72),color_name)
        for off in (-.75,0,.75):
            a=(wx+ux*r*.75+px_*off*r*.5,wy+uy*r*.75+py_*off*r*.5); b=(wx+ux*r*2.05+px_*off*r*1.1,wy+uy*r*2.05+py_*off*r*1.1)
            put(_cov_capsule_taper(xx,yy,a,b,r*.34,r*.25),color_name)
    def foot(ankle,color_name='shoe'):
        if ankle not in P: return
        ax,ay=P[ankle]; L=rad('foot',.045)
        if facing == 'back':
            # back view: a short vertical heel/sole volume under the shin, not a dot
            put(_cov_capsule_taper(xx, yy, (ax, ay - L*.10), (ax, ay + L*.42), L*.48, L*.66), color_name)
            put(_cov_ellipse(xx, yy, ax, ay + L*.52, L*.72, L*.34), color_name)
            return
        dirx=1 if facing!='left' else -1
        put(_cov_capsule_taper(xx,yy,(ax,ay),(ax+dirx*L*1.6,ay+L*.18),L*.72,L*.42),color_name)
        put(_cov_ellipse(xx,yy,ax,ay,L*.62,L*.50),color_name)
    # shoulder and hip girdles first: they overlap limb roots and the torso so
    # the figure reads as connected, not as detached limbs touching by one pixel.
    if 'shoulder_l' in P and 'shoulder_r' in P: put(_cov_capsule(xx,yy,P['shoulder_l'],P['shoulder_r'],rad('shoulder',.056)), 'shirt')
    if 'hip_l' in P and 'hip_r' in P: put(_cov_capsule(xx,yy,P['hip_l'],P['hip_r'],rad('hip',.052)), 'pants')
    for side in ('l','r'):
        if 'neck' in P and f'shoulder_{side}' in P: put(_cov_capsule_taper(xx,yy,P['neck'],P[f'shoulder_{side}'],rad('trapezius',.038),rad('shoulder',.046)), 'shirt')
    def draw_leg(side):
        limb(f'hip_{side}', f'knee_{side}', 'thigh', 'pants')
        limb(f'knee_{side}', f'ankle_{side}', 'shin', 'pants')
        foot(f'ankle_{side}')
    def draw_arm(side):
        limb(f'shoulder_{side}', f'elbow_{side}', 'upper_arm', 'shirt')
        limb(f'elbow_{side}', f'wrist_{side}', 'forearm', 'skin')
        hand(f'wrist_{side}', f'elbow_{side}')
    # Side view: the far arm/leg can sit behind the torso.  Back view: both
    # sides must stay visible, so both arms/legs are drawn after the torso.
    if facing != 'back':
        draw_arm(back); draw_leg(back)

    # Torso -> waist -> pelvis: overlapping tapered volumes.  Belt is a narrow
    # band bounded by actual waist width (not a full dark ellipse/hole).
    if 'chest' in P and 'pelvis' in P:
        cx, cy = P['chest']; px, py = P['pelvis']
        wx = cx + (px - cx) * .68; wy = cy + (py - cy) * .68
        cr = rad('chest', .075); pr = rad('pelvis', .07)
        wr = max(min(cr, pr) * .90, .5 * (cr + pr) * .82)
        put(_cov_capsule_taper(xx, yy, P['chest'], (wx, wy), cr, wr), 'shirt')
        put(_cov_capsule_taper(xx, yy, (wx, wy), P['pelvis'], wr * 1.03, max(pr, wr) * 1.02), 'pants')
        put(_cov_ellipse(xx, yy, px, py, max(pr * 1.15, wr * 1.12), max(pr, wr) * 1.02), 'pants')
        bw = min(wr * .98, cr * .98)
        bh = min(max(1.0, rad('belt', .012)), max(1.0, wr * .17))
        put(_cov_ellipse(xx, yy, wx, wy, bw, bh), 'belt')
    if 'head' in P and 'neck' in P:
        hx0, hy0 = P['head']; hr0 = rad('head', .055)
        put(_cov_capsule(xx, yy, (hx0, hy0 + hr0 * .55), P['neck'], rad('neck', .024)), 'skin')
    elif 'neck' in P and 'chest' in P:
        put(_cov_capsule(xx, yy, P['neck'], P['chest'], rad('neck', .024)), 'skin')
    if facing == 'back':
        for sd in ('l', 'r'): draw_leg(sd)
        for sd in ('l', 'r'): draw_arm(sd)
    else:
        draw_leg(front); draw_arm(front)
    # head + hair cap + nose triangle for facing (so facing has actual visual effect)
    if 'head' in P:
        hx, hy = P['head']; hr = rad('head', .055)
        # cranium + tapered jaw: not one simple circle
        put(_cov_ellipse(xx,yy,hx,hy-hr*.08,hr*.82,hr*.92), 'skin')
        put(_cov_ellipse(xx,yy,hx,hy+hr*.34,hr*.60,hr*.57), 'skin')
        if facing == 'back':
            put(_cov_ellipse(xx,yy,hx,hy-hr*.10,hr*.90,hr*.88), 'hair')
        else:
            put(_cov_ellipse(xx,yy,hx,hy-hr*.43,hr*.90,hr*.62), 'hair')
            dirx = 1.0 if facing=='right' else -1.0
            # small nose/face direction, not a full-face detail
            nose = ((xx - (hx + dirx*hr*.84))/max(hr*.26,1e-6))**2 + ((yy - (hy+hr*.12))/max(hr*.20,1e-6))**2
            put(np.clip(1.0-nose,0,1)*.94, 'skin')
    # support polygon/COM diagnostics, plus head-unit rough measure
    headr = rad('head', .055)
    ys = [p[1] for p in P.values()]
    heads_tall = round(((max(ys)-min(ys))+headr*2.0) / max(2*headr,1e-6), 2) if P and headr > 0 else None
    report = {'id': str(spec.get('id', spec.get('name','figure-0'))) if 'id' in spec or 'name' in spec else 'figure', 'support_mode': 'x_projection' if support_ok is not None else None, 'radii_clipped': sorted(_clipped),
              'center_of_mass': com, 'support_ok': support_ok, 'heads_tall': heads_tall, 'ik': ik_reports,
              'facing': facing, 'joints': len(P)}
    ctx.figure_reports.append(report)
    alpha = np.clip(acc,0.0,1.0)
    src = prem / np.maximum(alpha[...,None],1e-9)
    return np.clip(src,0.0,1.0), alpha * _opacity(spec), str(spec.get('blend','normal'))


def _opacity(spec):
    return float(spec.get('opacity',1.0))


def _paint_layer_opacity(out, spec):
    """Apply the figure layer's single true opacity to paint2d alpha exactly once."""
    return out[0], np.clip(out[1] * _opacity(spec), 0.0, 1.0), out[2]


def _audit_figure(ctx, record):
    if not hasattr(ctx, 'figure_backends'): ctx.figure_backends = []
    ctx.figure_backends.append(record)


def _hold_match(layer, target):
    return isinstance(layer, dict) and target in (str(layer.get('id', '')), str(layer.get('name', '')))


def _hold_contains(layers, target):
    for l in layers or []:
        if not isinstance(l, dict): continue
        if _hold_match(l, target): return True
        if isinstance(l.get('layers'), list) and _hold_contains(l['layers'], target): return True
    return False


def _hold_precheck(ctx, spec, hold):
    """Static scope/order/visibility gate before painting holding hands."""
    target = str(hold.get('object', '') or '')
    if not target: return False, 'hold_missing_object'
    if spec.get('visible') is False: return False, 'figure_invisible'
    try:
        if _opacity(spec) <= 1e-9: return False, 'figure_invisible'
    except Exception:
        pass
    frames = getattr(ctx, '_hold_frames', None) or []
    for fr in frames[:-1]:
        l = fr.get('layer')
        if isinstance(l, dict):
            if l.get('visible') is False: return False, 'container_invisible'
            try:
                if _opacity(l) <= 1e-9: return False, 'container_invisible'
            except Exception:
                pass
    for fr in reversed(frames):
        layers = fr.get('layers') or []
        idx = int(fr.get('index', 0))
        later = [j for j in range(idx + 1, len(layers)) if _hold_match(layers[j], target)]
        earlier = [j for j in range(0, idx + 1) if _hold_match(layers[j], target)]
        if len(later) == 1:
            t = layers[later[0]]
            if isinstance(t, dict):
                if t.get('visible') is False: return False, 'target_invisible'
                try:
                    if t.get('opacity') is not None and float(t.get('opacity')) <= 1e-9: return False, 'target_transparent'
                except Exception:
                    pass
            return True, None
        if len(later) > 1: return False, 'target_ambiguous'
        if earlier: return False, 'target_before_figure'
    if _hold_contains(getattr(ctx.spec, 'get', lambda *_: None)('layers', []), target):
        return False, 'target_out_of_scope'
    return False, 'target_missing'


def render_figure_layer(spec, ctx):
    """GVL `figure` handler. `renderer:"blender"` tries the fixed local 3D
    pipeline; any failure keeps the original pure-Python 2D figure and records a
    visible fallback warning (no exception, no external model).  The
    final-pixel audit is per figure: actual backend, cache hit/miss, fallback."""
    requested = str(spec.get('renderer', '')).lower()
    fid = str(spec.get('id', spec.get('name', 'figure'))) if ('id' in spec or 'name' in spec) else 'figure'
    capture = bool(getattr(ctx, '_capture_parts', False) or ctx.spec.get('__validationProbe'))
    # Round14: new local painter (not legacy flat fallback).
    # Return/part-mask probes must use the same paint2d pixels as the finished image.
    if requested in ('paint2d', 'painted', 'painted2d', '2dpaint'):
        flat = _render_figure_layer_2d(spec, ctx)
        try:
            from .paint2d import render_painted_figure
            _g = getattr(ctx, '_last_figure_geometry', None)
            _hold = _g.get('hold') if isinstance(_g, dict) else None
            _eff = _g; _pre_ok = True; _pre_reason = None
            if isinstance(_hold, dict):
                _pre_ok, _pre_reason = _hold_precheck(ctx, spec, _hold)
                if not _pre_ok:
                    _eff = dict(_g); _eff['hold'] = None
            out = _paint_layer_opacity(render_painted_figure(spec, ctx, _eff), spec)
            if isinstance(_hold, dict):
                _recs = []
                if not _pre_ok:
                    _recs.append({'figure': fid, 'after': str(_hold.get('object', '')), 'status': 'rejected', 'reason': _pre_reason, 'fallback': True, 'pixels': 0, '_claimed': True, '_done': True})
                else:
                    _errs = list(_g.get('_hold_errors') or [])
                    if _errs:
                        for _r in _errs: _recs.append({'figure': fid, 'after': str(_hold.get('object', '')), 'status': 'rejected', 'reason': _r, 'fallback': True, 'pixels': 0, '_claimed': True, '_done': True})
                    else:
                        try:
                            from .paint2d import render_hold_overlay
                            _ov = render_hold_overlay(spec, ctx, _g)
                            _errs = list(_g.get('_hold_errors') or [])
                            if _errs:
                                for _r in _errs: _recs.append({'figure': fid, 'after': str(_hold.get('object', '')), 'status': 'rejected', 'reason': _r, 'fallback': True, 'pixels': 0, '_claimed': True, '_done': True})
                            elif _ov is not None:
                                _osrc, _oalpha, _oinfo = _ov
                                _op = _opacity(spec)
                                _oalpha = np.clip(_oalpha * _op, 0.0, 1.0)
                                if float(_oalpha.max()) <= 1e-6:
                                    _recs.append({'figure': fid, 'after': str(_hold.get('object', '')), 'status': 'rejected', 'reason': 'figure_invisible', 'fallback': True, 'pixels': 0, '_claimed': True, '_done': True})
                                else:
                                    if not hasattr(ctx, '_hold_overlays'): ctx._hold_overlays = []
                                    _orec={'figure': fid, 'after': str(_hold.get('object', '')), 'src': _osrc, 'alpha': _oalpha, 'contacts': _oinfo.get('contacts', []), 'radii': _oinfo.get('radii', []), 'blend': 'normal', 'status': 'pending', 'fallback': False, 'pixels': 0, '_claimed': False, '_done': False}
                                    if _oinfo.get('fit'): _orec['fit'] = _oinfo['fit']
                                    if _oinfo.get('force'): _orec['force'] = _oinfo['force']
                                    ctx._hold_overlays.append(_orec)
                            else:
                                for _r in (_g.get('_hold_errors') or ['hold_no_hands']): _recs.append({'figure': fid, 'after': str(_hold.get('object', '')), 'status': 'rejected', 'reason': _r, 'fallback': True, 'pixels': 0, '_claimed': True, '_done': True})
                        except Exception as exc:  # noqa: BLE001
                            if not getattr(ctx, 'blender_failures', None): ctx.blender_failures = []
                            ctx.blender_failures.append('hold: ' + str(exc)[:200])
                if _recs:
                    if not hasattr(ctx, '_hold_overlays'): ctx._hold_overlays = []
                    ctx._hold_overlays.extend(_recs)
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'paint2d', 'actual': 'paint2d', 'fallback': False, 'cache_hit': None})
            return out
        except Exception as exc:  # keep old drawing, but no fake success
            if not getattr(ctx, 'blender_failures', None): ctx.blender_failures = []
            ctx.blender_failures.append('paint2d: ' + str(exc)[:300])
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'paint2d', 'actual': '2d', 'fallback': True, 'cache_hit': None, 'exception': str(exc)[:300]})
            return flat
    # Round14 assist3d: Blender is a temporary pose/silhouette/luma reference;
    # final pixels are a fresh paint2d repaint. If 3D is unavailable, the audit
    # records fallback=true (does not pretend 3D assist succeeded).
    if requested in ('assist3d', '3d_assist', 'paint_assist', '2d_assist3d') and not capture:
        flat = _render_figure_layer_2d(spec, ctx); geom = getattr(ctx, '_last_figure_geometry', None)
        guide = None; ref_ok = False; cache_hit = None; why = None
        if spec.get('__assist3dReference') is not None:
            guide = spec.get('__assist3dReference')
            ref_ok = isinstance(guide, dict)
        else:
            try:
                from .blender_figure import render_blender_figure
                ref_src, ref_a, _ = render_blender_figure(spec, ctx, geom, flat)
                used = ctx.blender_used[-1] if getattr(ctx, 'blender_used', None) else {}
                cache_hit = bool(used.get('cache_hit', used.get('cache', False)))
                luma = 0.2126*ref_src[...,0] + 0.7152*ref_src[...,1] + 0.0722*ref_src[...,2]
                guide = {'luma': luma, 'alpha': ref_a}; ref_ok = True
            except Exception as exc:  # noqa: BLE001
                if not getattr(ctx, 'blender_failures', None): ctx.blender_failures = []
                ctx.blender_failures.append('assist3d: ' + str(exc)[:300]); why = str(exc)[:300]
        try:
            from .paint2d import render_painted_figure
            out = _paint_layer_opacity(render_painted_figure(spec, ctx, geom, guide=guide), spec)
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'assist3d', 'actual': 'paint2d', 'fallback': not ref_ok,
                                'cache_hit': cache_hit, 'reference3d': 'blender3d' if ref_ok else None,
                                **({'exception': why} if why else {})})
            return out
        except Exception as exc:  # noqa: BLE001
            if not getattr(ctx, 'blender_failures', None): ctx.blender_failures = []
            ctx.blender_failures.append('assist3d-paint: ' + str(exc)[:300])
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'assist3d', 'actual': '2d', 'fallback': True, 'cache_hit': None, 'exception': str(exc)[:300]})
            return flat
    use3d = requested in ('blender', 'blender3d', 'blender3') and not capture
    if use3d:
        flat = _render_figure_layer_2d(spec, ctx)
        try:
            from .blender_figure import render_blender_figure
            out = render_blender_figure(spec, ctx, getattr(ctx, '_last_figure_geometry', None), flat)
            used = ctx.blender_used[-1] if getattr(ctx, 'blender_used', None) else {}
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'blender', 'actual': 'blender3d', 'fallback': False,
                                'cache_hit': bool(used.get('cache_hit', used.get('cache', False))), 'cache_key': used.get('cache_key')})
            return out
        except Exception as exc:  # noqa: BLE001 - keep original local renderer alive
            if not getattr(ctx, 'blender_failures', None): ctx.blender_failures = []
            ctx.blender_failures.append(str(exc)[:400])
            _audit_figure(ctx, {'figure_id': fid, 'requested': 'blender', 'actual': '2d', 'fallback': True,
                                'cache_hit': False, 'exception': str(exc)[:400]})
            try: print('BLENDER_FIGURE_FALLBACK: ' + str(exc)[:300])
            except Exception: pass
            return flat
    out = _render_figure_layer_2d(spec, ctx)
    if not capture:
        _audit_figure(ctx, {'figure_id': fid, 'requested': requested or '2d', 'actual': '2d', 'fallback': False, 'cache_hit': None})
    return out
