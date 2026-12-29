"""R15 read-only semantic audit for the 'two people by the sunset sea' class.
No edits, no model calls. Uses actual rendered part masks/layer alpha plus
geometric properties; layer ids are not used for pass/fail except as human
labels in evidence. Uncertain cases are 'review', not pass/fail."""
from __future__ import annotations
import re, math, copy
import numpy as np
from .core import render_gvl
from .preview_select import _nearest_gap
from .color import parse_color_rgba

LONG_HAIR = {'long', 'long_hair', 'flow', 'flowing'}

def infer_intent(prompt):
    """General semantic features; not a whole-sentence switch. Caller may override."""
    p = str(prompt or '').lower()
    no_occl = bool(re.search(r'(无遮挡|不遮挡|不被.{0,5}遮|没有被.{0,5}遮|unobstructed|not\s+(?:occluded|blocked|hidden))', p))
    intended_occl = (not no_occl) and bool(re.search(r'(太阳|日).{0,14}(?:被|在).{0,14}(?:遮挡|遮住|挡住|后面|身后|背后)|sun.{0,28}(?:behind|hidden|blocked|occluded)', p))
    sea = bool(re.search(r'海|sea\b|ocean|coast|beach|shore', p))
    sunset = bool(re.search(r'夕阳|落日|日落|晚霞|sunset|sundown|golden hour', p))
    return {'people_expected': 2 if re.search(r'一男一女|男女|双人|两人|一男一女|two people|couple|man and woman|man and a woman', p) else None,
            'long_hair_expected': bool(re.search(r'长发|long[- ]hair', p)),
            'sea_expected': sea, 'sunset_expected': sunset,
            'no_mountain_expected': bool(re.search(r'无山|没有山|不见山|no mountains?|without mountains?', p)),
            'sun_occlusion_intended': intended_occl}

def _walk_figs(layers):
    out = []
    for l in layers or []:
        if isinstance(l, dict):
            if l.get('type') == 'figure': out.append(l)
            if isinstance(l.get('layers'), list): out.extend(_walk_figs(l['layers']))
    return out

def _stats_luma(fill):
    if fill is None: return 0
    try:
        r, g, b, a = parse_color_rgba(fill)
        return .2126*r + .7152*g + .0722*b
    except Exception: return 0

def _event(status, code, detail=None, **ev):
    d = {'status': status, 'code': code}
    if detail: d['detail'] = detail
    d.update(ev); return d

def _inner(parts, prefix, other_x):
    """Pick the part on this figure nearest the other figure center by its mask centroid."""
    cand = []
    for k, m in parts.items():
        if not k.startswith(prefix): continue
        ys, xs = np.where(np.asarray(m) > .05)
        if len(xs): cand.append((abs(float(xs.mean()) - other_x), k, m))
    return (min(cand, key=lambda z: z[0])[2], min(cand, key=lambda z: z[0])[1]) if cand else (None, None)

def _contact_from_parts(records, W, H):
    # records: list of {name,parts} or raw parts dicts; geometric order by head centroid x.
    recs = []
    for idx, rec in enumerate(records or []):
        parts = rec.get('parts', rec) if isinstance(rec, dict) else {}
        if 'head' not in parts: continue
        ys, xs = np.where(np.asarray(parts['head']) > .05)
        if not len(xs): continue
        recs.append({'index': idx, 'parts': parts, 'hx': float(xs.mean())})
    if len(recs) < 2: return None
    recs.sort(key=lambda r: r['hx']); a, b = recs[0], recs[1]
    sh_a, ka = _inner(a['parts'], 'shoulder_', b['hx']); sh_b, kb = _inner(b['parts'], 'shoulder_', a['hx'])
    el_a, elka = _inner(a['parts'], 'elbow_', b['hx']); el_b, kelb = _inner(b['parts'], 'elbow_', a['hx'])
    if sh_a is None or sh_b is None: return {'status': 'review', 'reason': 'no-shoulder-part-masks'}
    gs = _nearest_gap(np.asarray(sh_a) > .05, np.asarray(sh_b) > .05)
    ge = _nearest_gap(np.asarray(el_a) > .05, np.asarray(el_b) > .05) if el_a is not None and el_b is not None else None
    tol = max(3.0, min(W, H) * .008)
    sg, eg = (None if gs is None else float(gs[0])), (None if ge is None else float(ge[0]))
    d = {'shoulder_gap_px': sg, 'elbow_gap_px': eg, 'tolerance_px': round(tol, 2), 'shoulder_parts': [ka, kb], 'elbow_parts': [elka, kelb]}
    if sg is not None and sg <= tol:
        d.update(status='pass', code='shoulder-contact', elbow_also_contact=bool(eg is not None and eg <= tol))
    elif eg is not None and eg <= tol:
        d.update(status='fail', code='elbow-contact-instead-of-shoulder')
    else:
        d.update(status='fail', code='no-shoulder-contact')
    return d


def _iter_figure_paths(spec):
    def walk(layers, prefix):
        for i,l in enumerate(layers or []):
            if not isinstance(l,dict): continue
            if l.get('type')=='figure': yield prefix+[i], l
            elif l.get('type')=='group' and isinstance(l.get('layers'),list): yield from walk(l['layers'], prefix+[i])
    yield from walk(spec.get('layers',[]), [])

def _path_layer(spec, path):
    layers=spec.get('layers',[]); l=None
    for i,k in enumerate(path):
        l=layers[k]
        if i+1<len(path): layers=l.get('layers',[])
    return l

def _fit_viewport(spec, out_hw, design_hw):
    """Pixel rectangle of the design canvas inside the final image.
    Follows render_gvl's contain placement exactly; no size-specific cases.
    Non-fit renders return the full output rectangle."""
    oh,ow=out_hw; dh,dw=design_hw
    fit=spec.get('fit') if isinstance(spec.get('fit'),dict) else None
    if fit is None: return 0,0,ow,oh
    scale=min(ow/dw,oh/dh)
    cw=max(1,int(round(dw*scale))); ch=max(1,int(round(dh*scale)))
    return (ow-cw)//2,(oh-ch)//2,cw,ch

def visible_figure_view(spec, im=None, st=None):
    """Authoritative final-composite visibility/contact for figures.
    A figure is visible iff hiding ONLY that figure changes the final rendered
    RGB (actual composite, incl. group opacity, occlusion, post). Visible
    shoulder/elbow parts = captured part masks * that carbon-difference mask.
    Names are not used for pass/fail. Returns diagnostic arrays in-process;
    callers put only summaries in JSON."""
    if im is None or st is None: im,st=render_gvl(spec, return_part_masks=True, return_layer_alpha=True)
    figs=list(_iter_figure_paths(spec)); hh,ww=im.shape[:2]; design_hw=(hh,ww)
    flat=[]
    for rec in st.get('_part_masks') or []:
        if rec.get('kind')=='figure' and isinstance(rec.get('parts'),dict): flat.append(rec.get('parts'))
        elif rec.get('kind')=='group':
            for ch in rec.get('children') or []:
                if isinstance(ch.get('parts'),dict): flat.append(ch.get('parts'))
    # Acceptance coordinates are the design grid (part masks, layer alpha, SDF
    # geometry and contact tolerances all live there). Fit/contain only places
    # that design into an output box: crop the actual final-image ablation diff
    # to the design viewport, then align that region back to the design grid.
    # This keeps thresholds and measured gaps resolution-independent.
    if flat:
        _ph,_pw=np.asarray(next(iter(flat[0].values()))).shape
        design_hw=(_ph,_pw)
    hh,ww=design_hw
    def _diff_on_audit_grid(d):
        if d.shape==(hh,ww): return d
        oh,ow=d.shape[:2]; ox,oy,cw,ch=_fit_viewport(spec,(oh,ow),(hh,ww))
        crop=d[oy:oy+ch,ox:ox+cw] if cw>0 and ch>0 else d
        if crop.shape==(hh,ww): return crop
        if crop.size==0: return np.zeros((hh,ww),bool)
        ys=np.linspace(0,crop.shape[0]-1,hh).round().astype(int)
        xs=np.linspace(0,crop.shape[1]-1,ww).round().astype(int)
        return crop[np.ix_(ys,xs)]
    matched=(len(flat)==len(figs))
    entries=[]
    for k,((path,layer),parts) in enumerate(zip(figs,flat)):
        if not matched: parts={}
        s2=copy.deepcopy(spec); _path_layer(s2,path)['visible']=False
        try:
            im2,_=render_gvl(s2); diff=np.any(np.abs(np.asarray(im,dtype=np.int16)-np.asarray(im2,dtype=np.int16))>0,axis=2)
            diff=_diff_on_audit_grid(diff)
        except Exception:
            diff=np.zeros((hh,ww),bool)
        area=int(diff.sum()); vis=area>=max(24,int(ww*hh*.0002))
        visible_parts={k:(np.asarray(v,float)*diff) for k,v in parts.items()} if vis else {}
        entries.append({'path':path,'names':[str(x) for x in (layer.get('id'),layer.get('name')) if x is not None],
                        'id':layer.get('id'),'name':layer.get('name'),'visible':bool(vis),'visible_pixels':area,
                        'visible_fraction':round(area/max(1,ww*hh),5),'parts':parts,'visible_parts':visible_parts})
    vcount=sum(1 for e in entries if e['visible'])
    cont=_contact_from_parts([{'name':str(e.get('id') or e.get('name') or i),'parts':e['visible_parts']} for i,e in enumerate(entries) if e['visible']],ww,hh) if vcount>=2 else None
    return {'entries':entries,'visible_count':vcount,'contact':cont,'parts_count':len(flat),'parts_match':matched}

def audit(spec, prompt=None, intent=None, render=True):
    """Return {'verdict':'pass|warn|review|fail','findings':[...],'intent':...,'metrics':...}.
    Manual input semantics do not affect the engine; this is a read-only checker."""
    intn = infer_intent(prompt if prompt is not None else ((spec.get('name') or '') + ' ' + (spec.get('description') or '')))
    if intent: intn.update(intent)
    W = float(spec.get('canvas',{}).get('width',960)); H = float(spec.get('canvas',{}).get('height',540))
    fs = []; figs = _walk_figs(spec.get('layers')); fs.append(_event('pass' if (intn.get('people_expected') in (None,len(figs))) else 'fail', 'figure-count', n=len(figs), expected=intn.get('people_expected')))
    if figs and all(str(f.get('facing','')).lower() == 'back' for f in figs): fs.append(_event('pass','back-view'))
    elif figs: fs.append(_event('warn','some-figure-not-back', faces=[str(f.get('facing')) for f in figs]))
    if intn.get('long_hair_expected'):
        longs=[str(f.get('id') or f.get('name') or i) for i,f in enumerate(figs) if str(f.get('paintHair','')).lower() in LONG_HAIR]
        if not figs: fs.append(_event('review','long-hair-unverifiable','no figure'))
        elif never_hair := (not longs): fs.append(_event('fail','long-hair-missing',n_long=0))
        else: fs.append(_event('pass','long-hair-present',n_long=len(longs),owners=longs, multiple=len(longs)>1))
    if not render:
        return {'verdict': 'review' if any(x['status']=='review' for x in fs) else ('fail' if any(x['status']=='fail' for x in fs) else 'pass'), 'findings': fs, 'intent': intn, 'metrics': {}}
    try:
        im, st = render_gvl(spec, return_part_masks=True, return_layer_alpha=True)
    except Exception as exc:
        fs.append(_event('fail','render-error',error=str(exc)[:240])); return {'verdict':'fail','findings':fs,'intent':intn,'metrics':{}}
    hh, ww = im.shape[:2]; la = st.get('_layer_alpha') or []
    # Layer alpha and SDF coordinates are design-space, even when fit places
    # the finished design into a different output aspect/dimensions.
    if la: hh, ww = np.asarray(la[0]).shape[:2]
    # R16.2 followup: visibility is judged by actual final composite ablation,
    # not by presence of a figure object or isolated group-child renders.
    vrep = visible_figure_view(spec, im, st)
    entries = vrep['entries']; parts = [e['parts'] for e in entries if e.get('parts')]
    visible_count = vrep['visible_count']; expected = intn.get('people_expected')
    if expected is not None:
        fs.append(_event('pass' if visible_count>=expected else 'fail', 'figure-visible-count', visible=visible_count, expected=expected, detail='final composite ablation (hide one figure; changed RGB pixels)'))
    else:
        fs.append(_event('pass' if visible_count else 'fail', 'figure-visible-count', visible=visible_count))
    # 1) An independent sdf ellipse over a head: detect by geometry, not by its id/name.
    overlays=[]
    for i,l in enumerate(spec.get('layers',[])):
        if not isinstance(l,dict) or l.get('type')!='sdf': continue
        m=re.search(r'sd_ellipse(?:_rot)?\s*\(\s*x\s*,\s*y\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)',str(l.get('sdf') or ''))
        if not m or not parts: continue
        cx,cy,rx,ry=map(float,m.groups())
        for rec in parts:
            hm=np.asarray(rec.get('head'))>.05
            ys,xs=np.where(hm)
            if not len(xs): continue
            hx,hy=float(xs.mean()),float(ys.mean()); hr=max(float(xs.max()-xs.min()+1),float(ys.max()-ys.min()+1))*.5
            if ((cx-hx)/max(rx,1e-6))**2+((cy-hy)/max(ry,1e-6))**2 <= .72 and rx>=hr*.55 and ry>=hr*.75:
                overlays.append({'layer':str(l.get('id') or l.get('name') or i),'head_center':[round(hx,1),round(hy,1)],'ellipse':[cx,cy,rx,ry]}); break
    fs.append(_event('fail','standalone-ellipse-covers-head',overlays=overlays) if overlays else _event('pass','no-standalone-ellipse-over-head'))
    # 2) shoulder vs elbow contact by actual *visible* part masks (geometry only)
    c = vrep.get('contact')
    if c is None: fs.append(_event('review','contact-unverifiable','fewer than two visible measurable figures'))
    else: fs.append({**c, 'status': c.get('status','review')})
    # 3) A field local effect with no alpha/mask covering most of the image.
    stains=[]; broad=[]
    for i,l in enumerate(spec.get('layers',[])):
        if not isinstance(l,dict) or l.get('type')!='field' or i>=len(la): continue
        cov=float(np.asarray(la[i]).mean()); b=str(l.get('blend','normal') or 'normal').lower()
        if b in ('normal','') and cov>.45 and not l.get('alpha') and not l.get('mask'):
            stains.append({'layer':str(l.get('id') or l.get('name') or i),'coverage':round(cov,3)})
        elif b in ('screen','add','lighten') and cov>.65:
            broad.append({'layer':str(l.get('id') or l.get('name') or i),'coverage':round(cov,3),'blend':b})
    fs.append(_event('fail','local-effect-stains-whole-image',stains=stains) if stains else _event('pass','no-unmasked-full-coverage-normal-field'))
    if broad: fs.append(_event('warn','broad-screen-effect-coverage',layers=broad,detail='broad light layer still needs visual review'))
    # 4) Warm circular disc hidden by figure alpha; explicit occlusion intent is kept.
    discs=[]
    for i,l in enumerate(spec.get('layers',[])):
        if not isinstance(l,dict) or l.get('type')!='sdf': continue
        m=re.search(r'sd_circle\s*\(\s*x\s*,\s*y\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)',str(l.get('sdf') or ''))
        if m and _stats_luma(l.get('fill'))>=.70: discs.append((float(m.group(3)),float(m.group(1)),float(m.group(2)),i))
    if discs and figs:
        rad,cx,cy,idx=max(discs)
        yy,xx=np.mgrid[0:hh,0:ww]; disk=((xx-cx)**2+(yy-cy)**2)<=rad*rad
        fm=np.zeros((hh,ww),bool)
        for i,l in enumerate(spec.get('layers',[])):
            if isinstance(l,dict) and i<len(la):
                if l.get('type')=='figure' or (l.get('type')=='group' and bool(_walk_figs(l.get('layers')))):
                    fm |= np.asarray(la[i])>.05
        cov=float((fm&disk).sum()/max(1,disk.sum()))
        ev={'disc_center':[cx,cy],'radius':rad,'figure_coverage':round(cov,3),'intended':bool(intn.get('sun_occlusion_intended'))}
        if cov>=.5 and not intn.get('sun_occlusion_intended'): fs.append(_event('fail','sun-disc-hidden-by-figures',**ev))
        elif cov>=.5: fs.append(_event('pass','sun-occlusion-intended',**ev))
        else: fs.append(_event('pass','sun-disc-visible',**ev))
    elif intn.get('sunset_expected'): fs.append(_event('review','sun-disc-not-identified'))
    bad=[x for x in fs if x['status']=='fail']; rev=[x for x in fs if x['status']=='review']; warn=[x for x in fs if x['status']=='warn']
    verdict='fail' if bad else ('review' if rev else ('warn' if warn else 'pass'))
    return {'verdict':verdict,'findings':fs,'intent':intn,'metrics':{'W':ww,'H':hh,'figure_count':len(figs),'visible_figure_count':visible_count,'part_count':len(parts),'visible_figures':[{'name':str(e.get('id') or e.get('name') or i),'visible':e['visible'],'visible_pixels':e['visible_pixels']} for i,e in enumerate(entries)],'contact':c}}

def fmt(a):
    lines=[f"verdict={a['verdict']}"]
    for x in a['findings']:
        lines.append(f"  [{x['status']}] {x['code']} " + ' '.join(f"{k}={v}" for k,v in x.items() if k not in ('status','code'))[:380])
    return '\n'.join(lines)

def main(argv=None):
    import json,sys
    from pathlib import Path
    a=list(sys.argv[1:] if argv is None else argv)
    if not a: raise SystemExit('usage: python -m genesis_engine.scene_audit SPEC.json [PROMPT]')
    spec=json.loads(Path(a[0]).read_text()); res=audit(spec, a[1] if len(a)>1 else None); print(json.dumps(res,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
