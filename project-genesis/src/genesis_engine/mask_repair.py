"""R14.1 model-plan-only repair of forward / zero-alpha placeholder mask refs.

Manual GVL rendering does NOT call this. New plans are normalized via
preview_select.select -> repair_unresolved_masks. Unresolved masks are never
silently treated as full-screen. If a later zero-alpha placeholder id has a
recognisable semantic (sea/sky/shore/land/...) and the plan has a geometric
horizon / shore anchor, add an explicit top-level mask expression. Otherwise
leave the reference unresolved (so validation still reports it) and record it.
"""
from __future__ import annotations

from .lexicon import ZH
import copy, re, math
import numpy as np

SEM = ('sea', 'ocean', 'water', 'sky', 'air', 'shore', 'beach', 'coast', 'sand', 'land', 'ground')
_F = r'[-+]?\d+(?:\.\d+)?'

def _bare_mask_name(ref):
    if isinstance(ref, str):
        n = ref.strip(); n = n[1:].strip() if n.startswith('!') else n
        if n and re.fullmatch(r'[A-Za-z_][\w.-]*', n): return n
    if isinstance(ref, dict) and isinstance(ref.get('ref'), str):
        return _bare_mask_name(ref['ref'])
    return None

def _walk_layers(layers):
    for i, l in enumerate(layers or []):
        if isinstance(l, dict):
            yield l
            if isinstance(l.get('layers'), list): yield from _walk_layers(l['layers'])

_HORIZON_ANCHOR_WORDS = (*ZH["mask_repair"]["horizon_terms"], 'horizon', 'waterline', 'sealine', 'sealevel')
_SHORE_ANCHOR_WORDS = (*ZH["mask_repair"]["shore_terms"], 'shoreline', 'coastline', 'waterfront')

def _anchor_y(spec, words, W, H):
    """Read a unique explicit horizontal-kind anchor y. Names are semantic,
    values are numeric. Ambiguous/conflicting anchors return None (do not guess)."""
    anchors=spec.get('anchors') if isinstance(spec.get('anchors'),dict) else {}
    vals=[]
    for k,v in anchors.items():
        nm=str(k).lower().replace('_','').replace('-','').replace(' ','')
        if not any(w.lower() in nm for w in words): continue
        y=None
        if isinstance(v,(list,tuple)) and len(v)>=2 and isinstance(v[1],(int,float)) and not isinstance(v[1],bool): y=float(v[1])
        elif isinstance(v,dict) and isinstance(v.get('y'),(int,float)): y=float(v['y'])
        elif isinstance(v,(int,float)) and not isinstance(v,bool): y=float(v)
        if y is not None and math.isfinite(y) and 0.0 < y < H: vals.append(round(y,4))
    u=set(vals)
    return next(iter(u)) if len(u)==1 else None

def _anchor_horizon(spec,W,H): return _anchor_y(spec,_HORIZON_ANCHOR_WORDS,W,H)
def _anchor_shore(spec,W,H): return _anchor_y(spec,_SHORE_ANCHOR_WORDS,W,H)

def _horizon_from(spec, W, H):
    """Get a horizon y from a line-like layer named *horizon* (generic geometry).
    Accepts horizontal sd_segment(a,b,c,d) / sd_box center; otherwise None."""
    ay=_anchor_horizon(spec,W,H)
    if ay is not None: return ay
    for l in _walk_layers(spec.get('layers')):
        nm = (str(l.get('id') or '') + ' ' + str(l.get('name') or '') + ' ' + str(l.get('description') or '')).lower()
        if 'horizon' not in nm and ZH["mask_repair"]["horizon"][0] not in nm and ZH["mask_repair"]["horizon"][1] not in nm: continue
        txt = str(l.get('sdf') or l.get('field') or '')
        m = re.search(r'sd_segment\s*\(\s*x\s*,\s*y\s*,\s*('+_F+r')\s*,\s*('+_F+r')\s*,\s*('+_F+r')\s*,\s*('+_F+r')', txt)
        if m:
            y1,y2=float(m.group(2)),float(m.group(4))
            if abs(y1-y2) <= max(2.0,W*.004): return (y1+y2)*.5
        m = re.search(r'sd_box\s*\(\s*x\s*,\s*y\s*,\s*'+_F+r'\s*,\s*('+_F+r')\s*,\s*'+_F+r'\s*,\s*('+_F+r')', txt)
        if m:
            y=float(m.group(1)); hh=float(m.group(2));
            if hh <= max(8.0,H*.03): return y
    return None

def _shore_y(spec, W, H, horizon):
    """Read an approximate shore line y from an explicit shore-named element.
    Numeric constants in that element's expression are inspected; pick the
    largest finite number inside the canvas below the horizon (e.g. 490).
    No prompt words involved."""
    ay=_anchor_shore(spec,W,H)
    if ay is not None: return ay
    vals=[]
    for l in _walk_layers(spec.get('layers')):
        nm = (str(l.get('id') or '') + ' ' + str(l.get('name') or '')).lower()
        if 'shore' not in nm and ZH["mask_repair"]["shore"] not in nm: continue
        txt = str(l.get('sdf') or l.get('field') or '')
        for num in re.findall(_F, txt):
            try: n=float(num)
            except: continue
            if horizon + 2 < n < H*.98: vals.append(n)
    if not vals: return None  # no trusted shoreline -> do not guess
    return max(set(vals), key=vals.count)

def repair_anchor_masks(spec):
    """R16.2 model-plan-only: repair unparseable/placeholder or polarity-reversed
    top-level sea/sky masks when an explicit horizontal waterline/horizon anchor
    exists. If an explicit shore anchor exists, sea is bounded to water between
    waterline and shoreline. Existing valid correct masks are never changed; no
    anchor -> no guess (return original). Manual render never calls this."""
    if not isinstance(spec,dict): return spec, {'applied':False,'items':[],'reason':'not-object'}
    out=copy.deepcopy(spec); masks=out.get('masks') if isinstance(out.get('masks'),dict) else None
    if not isinstance(masks,dict): return spec, {'applied':False,'items':[],'reason':'no-masks'}
    W=float(out.get('canvas',{}).get('width',960)); H=float(out.get('canvas',{}).get('height',540))
    h=_anchor_horizon(out,W,H)
    if h is None: return spec, {'applied':False,'items':[],'reason':'no-explicit-horizontal-waterline-anchor'}
    s=_anchor_shore(out,W,H)
    # Only referenced masks are candidates: a mask that no layer reads cannot be the failure.
    used=set()
    for l in _walk_layers(out.get('layers')):
        for key in ('mask','clip'):
            if key in l:
                n=_bare_mask_name(l[key])
                if n: used.add(n)
    def sem(name):
        nm=str(name).lower().replace('_','').replace('-','').replace(' ','')
        base=nm[:-4] if nm.endswith('mask') else nm
        if base in ('sea','ocean','water','seawater',*ZH["mask_repair"]["sea"]): return 'sea'
        if base in ('sky','air',*ZH["mask_repair"]["sky"]): return 'sky'
        return None
    # Use the same safe evaluator as the renderer for just this validity/direction test.
    from .core import RenderContext
    try: ctx=RenderContext(out,max(1,int(W)),max(1,int(H)),int(out.get('seed',0) or 0))
    except Exception: return spec, {'applied':False,'items':[],'reason':'cannot-evaluate-mask-context'}
    ys=np.asarray(ctx.env.get('y'),dtype=np.float64)
    topband=(ys>=h-28)&(ys<h-2); botband=(ys>h+2)&(ys<=h+35)
    def _placeholder_hint(defn):
        if isinstance(defn,str): txt=defn
        elif isinstance(defn,dict): txt=str(defn.get('sdf') or defn.get('expr') or '')
        else: return False
        return bool(re.search(ZH["mask_repair"]["placeholder"],txt,re.I))
    def def_value(defn):
        if isinstance(defn,str):
            v=np.clip(np.asarray(ctx.eval(defn),float),0,1)
        elif isinstance(defn,dict) and 'sdf' in defn:
            d=np.asarray(ctx.eval(defn['sdf']),float); aa=float(defn.get('aa',1.0)); v=np.clip(0.5-d/max(aa,1e-6),0,1)
        elif isinstance(defn,dict) and 'expr' in defn:
            v=np.clip(np.asarray(ctx.eval(defn['expr']),float),0,1)
        else: return None
        return np.broadcast_to(v,(int(H),int(W)))
    def expr_for(kind):
        sky=f'clip(({h+1.5:.2f} - y)/3.0,0,1)'
        sea=f'clip((y - {h-1.5:.2f})/3.0,0,1)'
        if s is not None and s>h+2.0: sea+=f'*clip(({s+1.5:.2f} - y)/3.0,0,1)'
        return sky if kind=='sky' else sea
    items=[]
    for name in list(masks):
        kind=sem(name)
        if kind is None or name not in used: continue
        defn=masks[name]; invalid=False; v=None
        if isinstance(defn,dict) and defn.get('invert') is True:
            continue  # explicit inversion is authored intent; never auto-rewrite it
        try: v=def_value(defn)
        except Exception:
            invalid=_placeholder_hint(defn)
            if not invalid: continue  # safety refusal / syntax error: leave for renderer to reject
        if v is None and not invalid: continue  # unsupported definition form: not proven invalid, leave untouched
        reversed_=False
        if not invalid:
            try:
                at=float(np.mean(v[topband])); ab=float(np.mean(v[botband]))
                # only strong sky polarity reversal counts; uncertain stays untouched
                reversed_=(kind=='sky' and at<.15 and ab>.85)
            except Exception: invalid=False
        if not (invalid or reversed_): continue
        new=expr_for(kind); old=defn
        masks[name]=new
        items.append({'mask':name,'semantic':kind,'old':old,'new':new,'reason':('unparseable-placeholder' if invalid else 'reversed-polarity'),'horizon_anchor_y':h,'shore_anchor_y':s})
    if not items: return spec, {'applied':False,'items':[],'horizon_anchor_y':h,'shore_anchor_y':s}
    out['masks']=masks
    rep={'applied':True,'horizon_anchor_y':h,'shore_anchor_y':s,'items':items,'never_fullscreen_default':True,'requires_explicit_horizon_anchor':True}
    out['maskRepairs']=rep
    return out,rep

def repair_figure_joint_units(spec):
    """R16.2 model-plan-only unit repair. In a container (top level or a group)
    where ALL direct figures clearly use absolute pixel coordinates for joints
    (within [0,W]x[0,H], values >1) AND their radii are normalized, divide the
    x/y positions by W/H. Also scale same-unit support and IK targets. Any
    normalized figure, mixed units, missing radii or pose ambiguity -> no
    conversion and a warning (never guess). Manual rendering never calls this."""
    if not isinstance(spec,dict): return spec,{'applied':False,'items':[],'warnings':[]}
    out=copy.deepcopy(spec); W=float(out.get('canvas',{}).get('width',960)); H=float(out.get('canvas',{}).get('height',540))
    items=[]; warnings=[]
    def label(l): return str(l.get('id') or l.get('name') or 'figure')
    def containers(layers,path):
        if not isinstance(layers,list): return
        yield path,layers
        for l in layers:
            if isinstance(l,dict) and l.get('type')=='group' and isinstance(l.get('layers'),list):
                yield from containers(l['layers'],path+'/'+str(l.get('name') or l.get('id') or 'group'))
    def numeric_pair(p): return isinstance(p,(list,tuple)) and len(p)>=2 and all(isinstance(z,(int,float)) and not isinstance(z,bool) and math.isfinite(float(z)) for z in p[:2])
    def classify(f):
        if not isinstance(f,dict) or f.get('type')!='figure': return ('skip',None)
        j=f.get('joints')
        if not isinstance(j,dict) or len(j)<4: return ('unknown','joints missing/short')
        if f.get('pose') is not None: return ('unknown','pose override')
        arr=[p for p in j.values() if numeric_pair(p)]
        if len(arr)!=len(j): return ('unknown','non-numeric joint')
        xs=[float(p[0]) for p in arr]; ys=[float(p[1]) for p in arr]
        norm=all(-.2<=x<=1.2 for x in xs) and all(-.2<=y<=1.2 for y in ys)
        inpx=all(-.02*W<=x<=1.02*W for x in xs) and all(-.02*H<=y<=1.02*H for y in ys) and (max(xs)>1.5 or max(ys)>1.5)
        rad=f.get('radii')
        radok=isinstance(rad,dict) and len(rad)>0 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(float(v)) and 0<float(v)<.5 for v in rad.values())
        if norm: return ('normalized',None)
        if inpx and radok:
            # post-scale points must form a plausible contained normalized skeleton
            if all(-.2<=x/W<=1.2 for x in xs) and all(-.2<=y/H<=1.2 for y in ys): return ('pixel',None)
        if inpx or (max(xs)>1.5 and radok): return ('unknown','pixel joints but radii not clearly normalized')
        return ('unknown','unit not clearly pixel or normalized')
    for path,layers in containers(out.get('layers',[]),'layers'):
        figs=[l for l in layers if isinstance(l,dict) and l.get('type')=='figure']
        if not figs: continue
        cls=[classify(f) for f in figs]
        if any(c[0]=='pixel' for c in cls) and not all(c[0]=='pixel' for c in cls):
            warnings.append({'action':'figure-joint-units-ambiguous','container':path,'figures':[label(f) for f in figs],'reason':'mixed pixel/normalized/unknown units; no conversion'})
            continue
        if not all(c[0]=='pixel' for c in cls):
            # unknown reasons get visible warning; normalized is fine and untouched.
            for f,c in zip(figs,cls):
                if c[0]=='unknown': warnings.append({'action':'figure-joint-units-ambiguous','container':path,'figure':label(f),'reason':c[1]})
            continue
        # all direct figures in this container are unambiguous pixel coords with normalized radii
        for f in figs:
            for k,v in f['joints'].items(): f['joints'][k]=[float(v[0])/W,float(v[1])/H]
            if isinstance(f.get('support'),list):
                f['support']=[[float(q[0])/W,float(q[1])/H] if numeric_pair(q) else q for q in f['support']]
            if isinstance(f.get('ik'),list):
                for req in f['ik']:
                    if isinstance(req,dict) and numeric_pair(req.get('target')):
                        req['target']=[float(req['target'][0])/W,float(req['target'][1])/H]
        items.append({'action':'normalize-pixel-figure-joints','container':path,'figures':[label(f) for f in figs],'x_divisor':W,'y_divisor':H,'fields':['joints','support','ik.target']})
    rep={'applied':bool(items),'items':items,'warnings':warnings}
    if items: out['figureJointUnitRepairs']=rep
    return (out if items else spec),rep

def repair_unresolved_masks(spec):
    """Return (fixed_spec, report). Applies only semantic forward/placeholder repair."""
    if not isinstance(spec, dict): return spec, {'applied': False, 'items': []}
    out=copy.deepcopy(spec); W=float(out.get('canvas',{}).get('width',960)); H=float(out.get('canvas',{}).get('height',540))
    original=copy.deepcopy(spec); masks=out.get('masks') if isinstance(out.get('masks'),dict) else {}
    all_ids={str(l.get('id') or '') for l in _walk_layers(out.get('layers'))}
    # top-level processing order approximates draw order for mask scoping
    seen=set(); unresolved=[]
    def look_ref(ref):
        n=_bare_mask_name(ref); return n
    for l in _walk_layers(out.get('layers')):
        if not isinstance(l,dict): continue
        for key in ('mask','clip'):
            if key in l:
                n=look_ref(l[key])
                if n and n not in masks and n not in seen: unresolved.append((l,n,key))
        if l.get('type')=='figure': pass
        if l.get('id'): seen.add(str(l['id']))
    # also top-level mask objects referencing nonexistent names
    if not unresolved: return spec, {'applied': False, 'items': []}
    horizon=_horizon_from(out,W,H)
    for l,n,key in unresolved:
        # only fix if an actual later id (often alpha:0 placeholder) exists or semantic is recognised
        low=n.lower(); semantic=None
        if 'sea' in low or 'ocean' in low: semantic='sea'
        elif 'sky' in low: semantic='sky'
        elif 'shore' in low or 'beach' in low or 'coast' in low: semantic='shore'
        elif 'land' in low or 'ground' in low: semantic='land'
        if semantic is None or horizon is None: continue
        if n in masks: continue
        if semantic=='sea': expr=f'clip((y-{horizon-1.5})/3.0,0,1)'
        elif semantic=='sky': expr=f'clip(({horizon+1.5}-y)/3.0,0,1)'
        elif semantic=='shore':
            sy=_shore_y(out,W,H,horizon)
            if sy is None: continue  # trusted shoreline required; no guessing
            expr=f'clip((y-{sy-1.5})/3.0,0,1)'  # shoreline DOWNWARD, not horizon->shore
        else:
            sy=_shore_y(out,W,H,horizon)
            if sy is None: continue
            expr=f'clip((y-{sy})/3.0,0,1)'
        masks[n]=expr; out['masks']=masks
    if not any(n in masks for _,n,_ in unresolved): return spec, {'applied': False, 'items': []}
    # remove only zero-alpha placeholder layers whose id is now used as a repaired mask
    fixed_ids={n for _,n,_ in unresolved if n in masks}; removed=[]; kept=[]
    for l in out.get('layers',[]):
        if isinstance(l,dict) and str(l.get('id') or '') in fixed_ids and l.get('type')=='solid' and (float(l.get('alpha',1) or 0)==0 or float(l.get('opacity',1) or 0)==0):
            removed.append(str(l.get('id'))); continue
        kept.append(l)
    out['layers']=kept
    # If a layer called sunReflect/reflection appears before the sea body (or
    # without a mask), confine it to the repaired water region and put it after
    # the sea layer. It must not light the sky with an unmasked exp(y-392) glow.
    reflect_notes=[]; horizons=horizon
    sea_masks={n for n in masks if 'sea' in n.lower() and n not in fixed_ids or (n in fixed_ids and 'sea' in n.lower())}
    sea_name='seaMask' if 'seaMask' in masks else next(iter(sea_masks), None)
    layers_now=out.get('layers',[])
    if sea_name and horizons is not None and _shore_y(out,W,H,horizons) is not None:
        def is_reflect(l): return isinstance(l,dict) and ('reflect' in (str(l.get('id') or '')+' '+str(l.get('name') or '')).lower() or ZH["mask_repair"]["reflection"] in str(l.get('name') or ''))
        def is_sea(l): return isinstance(l,dict) and ('sea' in (str(l.get('id') or '')+' '+str(l.get('name') or '')).lower()) and not is_reflect(l)
        for i in range(len(layers_now)-1,-1,-1):
            l=layers_now[i]
            if not is_reflect(l): continue
            l['mask']=sea_name; reflect_notes.append({'layer':str(l.get('id') or l.get('name')),'action':'mask-water','mask':sea_name})
            w=next((j for j,x in enumerate(layers_now) if is_sea(x) and j!=i), None)
            if w is not None and i < w:
                item=layers_now.pop(i); w=next((j for j,x in enumerate(layers_now) if x is item), -1); w=next((j for j,x in enumerate(layers_now) if is_sea(x)), len(layers_now)-1); layers_now.insert(w+1,item); reflect_notes.append({'layer':str(l.get('id') or l.get('name')),'action':'moved-after-sea'})
    out['layers']=layers_now
    report={'applied':True,'horizon_y':horizon,'items':[{'mask':n,'action':'semantic-expression','semantic':('sea' if 'sea' in n.lower() else 'sky' if 'sky' in n.lower() else 'shore' if ('shore' in n.lower() or 'beach' in n.lower() or 'coast' in n.lower()) else 'land'),'expression':masks[n]} for _,n,_ in unresolved if n in masks],'removed_zero_placeholder_layers':removed,'reflection_repairs':reflect_notes,'never_fullscreen_default':True,'trusted_shore_required':True}
    out['maskRepairs']=report
    return out,report

def repair_plan_semantics(spec):
    """Clearly-detectable model-plan mistakes (manual GVL still strict):
    ground SDF sign, opaque full-screen rimLight fields, standalone hair shapes.
    Returns (fixed_spec, report). No prompt sentence matching."""
    if not isinstance(spec,dict): return spec, {'applied':False,'items':[]}
    out=copy.deepcopy(spec); items=[]; layers=out.get('layers') if isinstance(out.get('layers'),list) else []
    def label(l): return (str(l.get('id') or '')+' '+str(l.get('name') or '')).lower()
    # 1) Ground-ish sdf written y - c fills the sky (negative=inside); flip to c - y.
    for l in layers:
        if not isinstance(l,dict) or l.get('type')!='sdf': continue
        nm=label(l); sd=str(l.get('sdf') or '')
        if any(w in nm for w in ('sand','ground','land','earth','shore','mud','soil','beach','terrain',*ZH["mask_repair"]["ground"])):
            m=re.fullmatch(r'\s*y\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*',sd)
            if m:
                l['sdf']=f'{m.group(1)} - y'; items.append({'action':'flip-ground-sdf','layer':l.get('id') or l.get('name'),'from':sd,'to':l['sdf']})
    # 2) Opaque full-frame rimLight/glow fields with screen blend tint everything.
    for i in range(len(layers)-1,-1,-1):
        l=layers[i]
        if not isinstance(l,dict): continue
        nm=label(l).replace('_','').replace(' ','')
        if ('rimlight' in nm or 'rimglow' in nm or 'edgeglow' in nm) and l.get('type') in ('field','gradient','solid') and not l.get('mask'):
            items.append({'action':'remove-opaque-fullframe-rimlight','layer':l.get('id') or l.get('name')}); layers.pop(i)
    # 3) Back figure: use figure paintHair:'long' only for the named/overlapping
    # person; never a standalone sd_ellipse pasted over a head.
    figs=[]
    def ff(ls):
        for l in ls or []:
            if isinstance(l,dict) and l.get('type')=='figure': figs.append(l)
            if isinstance(l,dict) and isinstance(l.get('layers'),list): ff(l['layers'])
    ff(layers)
    W=float(out.get('canvas',{}).get('width',960)); H=float(out.get('canvas',{}).get('height',540))
    text=(str(out.get('name') or '')+' '+str(out.get('description') or '')).lower()
    def head_geom(f):
        h=(f.get('joints') or {}).get('head'); rh=(f.get('radii') or {}).get('head',.05)
        if not isinstance(h,(list,tuple)) or len(h)<2: return None
        return (float(h[0])*W,float(h[1])*H,float(rh)*H)
    def ellipse_geom(l):
        m=re.search(r'sd_ellipse(?:_rot)?\s*\(\s*x\s*,\s*y\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)',str(l.get('sdf') or ''))
        return tuple(map(float,m.groups())) if m else None
    def who(s):
        s=re.sub(r'(?<=[a-z0-9])(?=[A-Z])',' ',str(s)).lower(); z=set()
        if re.search(ZH["mask_repair"]["female"],s): z.add('female')
        if re.search(ZH["mask_repair"]["male"],s): z.add('male')
        return z
    who_text=who(text); long_requested=(ZH["mask_repair"]["long_hair"] in text or 'long hair' in text or 'long-haired' in text)
    def is_long_fig(f): return str(f.get('paintHair','')).lower() in ('long','long_hair','flow','flowing') or (long_requested and bool(who((str(f.get('id') or '')+' '+str(f.get('name') or '')))&who_text))
    owners=[]
    for i in range(len(layers)-1,-1,-1):
        l=layers[i]
        if not isinstance(l,dict) or l.get('type')!='sdf': continue
        nm=label(l)
        if not ('hair' in nm or ZH["mask_repair"]["hair"][0] in nm or ZH["mask_repair"]["hair"][1] in nm): continue
        eg=ellipse_geom(l)
        if eg is None: continue
        cx,cy,rx,ry=eg; hit=[]; tall_only=[]
        for k,f in enumerate(figs):
            hg=head_geom(f)
            if hg is None: continue
            hx,hy,rh=hg; inside=((cx-hx)/max(rx,1e-6))**2+((cy-hy)/max(ry,1e-6))**2 <= .70
            normal=(abs(cx-hx)<=rh*.75 and abs(cy-hy)<=rh*1.25 and rx<=rh*1.8 and ry<=rh*1.8)
            # Long hair layer verified in R14.2: unique head-centered vertical ellipse up to 4.5 head radii, but only if this
            # figure is clearly already/named long-haired. No inference for other objects.
            tall=(is_long_fig(f) and inside and abs(cx-hx)<=rh*.75 and abs(cy-hy)<=rh*1.5 and rx<=rh*1.8 and ry<=rh*4.5)
            if normal or tall:
                hit.append(k)
                if tall and not normal: tall_only.append(k)
        if len(hit)==1:  # unambiguous head overlap only
            owners.append(hit[0]); items.append({'action':'remove-standalone-hair-shape','layer':l.get('id') or l.get('name'),'owner':str(figs[hit[0]].get('id') or figs[hit[0]].get('name')),'long_ellipse':bool(tall_only)}); layers.pop(i)
    targets=set(owners)
    if long_requested and not targets:
        cand=[k for k,f in enumerate(figs) if who((str(f.get('id') or '')+' '+str(f.get('name') or '')))&who_text]
        if len(cand)==1: targets.add(cand[0])
    if long_requested and len(targets)==1:
        k=next(iter(targets)); f=figs[k]
        if str(f.get('facing','')).lower()=='back':
            f['paintHair']='long'; items.append({'action':'figure-paintHair-long','layer':f.get('id') or f.get('name')})
    # 4) Named local effect fields whose field is a bounded 0..1 falloff but
    # colors[0] is an opaque background: no alpha/mask made a full-screen stain.
    # Only this closed name set + verified range; ordinary background untouched.
    local_tokens=('footshadow','shoreshadow','seashimmer','shorefoam','sunglow','horizonhaze','rimglow','shadow','shimmer','glow','haze')
    # Strict bounded grammar only: product of exp(-abs(axis-c)/d) terms with a
    # positive numeric denominator. No eval; the original engine evaluates the
    # expression later with its normal renderer. Anything else is left untouched.
    num=r'[0-9]+(?:\.[0-9]+)?'
    term=rf'exp\s*\(\s*-\s*abs\s*\(\s*(?:x|y)\s*-\s*{num}\s*\)\s*/\s*{num}\s*\)'
    bounded=re.compile(rf'^{term}(?:\s*\*\s*{term})*$')
    fbm_term=rf'fbm\s*\(\s*(?:x|y)\s*\*\s*{num}\s*,\s*{num}\s*,\s*[0-9]+\s*,\s*{num}\s*,\s*{num}\s*,\s*[0-9]+\s*\)'
    smooth_term=rf'smoothstep\s*\(\s*0(?:\.0+)?\s*,\s*{num}\s*,\s*{fbm_term}\s*\)'
    bounded_cloud=re.compile(rf'^{term}\s*\*\s*{smooth_term}$')
    def strict_bounded(expr):
        e=str(expr).strip()
        # allow one redundant pair of enclosing parentheses
        if e.startswith('(') and e.endswith(')'): e=e[1:-1].strip()
        # fbm is documented [0,1], smoothstep is clamped [0,1]; exp falloff (0,1].
        return bool(bounded.fullmatch(e) or bounded_cloud.fullmatch(e))
    for l in layers:
        if not isinstance(l,dict) or l.get('type')!='field' or 'mask' in l or l.get('alpha') not in (None,''): continue
        nm=label(l).replace('_','').replace(' ','')
        if not any(tok in nm for tok in local_tokens): continue
        expr=str(l.get('field') or '')
        if not strict_bounded(expr): continue
        l['alpha']=f'clip(({expr}),0,1)'; items.append({'action':'normalize-local-field-alpha','layer':l.get('id') or l.get('name'),'bounds':'0..1 by strict product-exp grammar'})

    # 5) Sun disc hidden behind figures: move disc and reliably same-axis light
    # layers horizontally to clear whitespace. Explicit occlusion intent kept.
    def _sun_intent():
        for l in layers:
            if isinstance(l,dict) and any(l.get(k) is True for k in ('occludeWithFigures','behindFigures','occludedByFigures','intentionalSunOcclusion')): return True
        if any(out.get(k) in (True,'intentional','preserve') for k in ('sunOcclusionIntent','sunOcclusion','occludeSun')): return True
        tt=text
        if re.search(ZH["mask_repair"]["visible_sun"],tt): return False
        return bool(re.search(ZH["mask_repair"]["hidden_sun"],tt))
    disc_i=None; dc=None
    for ii,l in enumerate(layers):
        if not isinstance(l,dict): continue
        _lnorm=label(l).replace('_','').replace(' ','')
        if 'sundisc' not in _lnorm and 'sundisk' not in _lnorm: continue
        m=re.search(r'sd_circle\s*\(\s*x\s*,\s*y\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)\s*,\s*([-+.\d]+)',str(l.get('sdf') or ''))
        if m: disc_i=ii; dc=tuple(map(float,m.groups())); break
    if disc_i is not None and dc is not None and not _sun_intent() and figs:
        scx,scy,sr=dc; boxes=[]
        for f in figs:
            jj=f.get('joints') or {}; pts=[]
            for vv in jj.values():
                if isinstance(vv,(list,tuple)) and len(vv)>=2:
                    try: pts.append((float(vv[0])*W,float(vv[1])*H))
                    except Exception: pass
            if not pts: continue
            rad=(f.get('radii') or {}); pad=max([float(x) for x in rad.values() if isinstance(x,(int,float))] or [.04])*H*1.02
            boxes.append((min(p[0] for p in pts)-pad,min(p[1] for p in pts)-pad,max(p[0] for p in pts)+pad,max(p[1] for p in pts)+pad))
        def covers(x,y,r):
            for x0,y0,x1,y1 in boxes:
                nx=min(max(x,x0),x1); ny=min(max(y,y0),y1)
                if (x-nx)**2+(y-ny)**2 < r*r: return True
            return False
        if boxes and covers(scx,scy,sr):
            newx=None
            for d in range(1,int(W)+1):
                for cand in (scx+d,scx-d):
                    if cand-sr>=2 and cand+sr<=W-2 and not covers(cand,scy,sr): newx=cand; break
                if newx is not None: break
            if newx is not None:
                dx=newx-scx; moved=[]; oldlit=re.search(r'(\d+(?:\.\d+)?)',str(scx)).group(1) if False else None
                def shifttxt(txt):
                    def rc(m): return m.group(1)+(str(float(m.group(2))+dx) if abs(float(m.group(2))-scx)<.01 else m.group(2))
                    txt=re.sub(r'(\bx\s*-\s*)([-+]?\d+(?:\.\d+)?)',rc,txt)
                    def rc2(m): return (str(float(m.group(1))+dx) if abs(float(m.group(1))-scx)<.01 else m.group(1))+m.group(2)
                    txt=re.sub(r'([-+]?\d+(?:\.\d+)?)(\s*-\s*x\b)',rc2,txt)
                    # center argument of sd_circle/ellipse (absolute coordinate)
                    def cc(m):
                        v=float(m.group(2)); return m.group(1)+(str(v+dx) if abs(v-scx)<.01 else m.group(2))
                    return re.sub(r'(sd_(?:circle|ellipse|ellipse_rot)\s*\(\s*x\s*,\s*y\s*,\s*)([-+]?\d+(?:\.\d+)?)',cc,txt)
                def xanchors(l):
                    vals=set()
                    for kk in ('sdf','field','alpha'):
                        if isinstance(l.get(kk),str):
                            for mm in re.finditer(r'\bx\s*-\s*([-+]?\d+(?:\.\d+)?)',l[kk]): vals.add(float(mm.group(1)))
                            for mm in re.finditer(r'([-+]?\d+(?:\.\d+)?)\s*-\s*x\b',l[kk]): vals.add(float(mm.group(1)))
                            for mm in re.finditer(r'sd_(?:circle|ellipse|ellipse_rot)\s*\(\s*x\s*,\s*y\s*,\s*([-+]?\d+(?:\.\d+)?)',l[kk]): vals.add(float(mm.group(1)))
                    if isinstance(l.get('center'),(list,tuple)) and len(l['center'])>=2:
                        try: vals.add(float(l['center'][0])*W)
                        except Exception: pass
                    return vals
                relwords=('sun','glow','shimmer','reflect','glint','halo',*ZH["mask_repair"]["light"])
                for ii,l in enumerate(layers):
                    if not isinstance(l,dict): continue
                    nm=(str(l.get('id') or '')+' '+str(l.get('name') or '')).lower()
                    if not any(z in nm for z in relwords): continue
                    va=xanchors(l)
                    if va != {scx}: continue   # only statistically same absolute x-axis, otherwise leave untouched
                    changed=False
                    for kk in ('sdf','field','alpha'):
                        if isinstance(l.get(kk),str):
                            nt=shifttxt(l[kk])
                            if nt!=l[kk]: l[kk]=nt; changed=True
                    if isinstance(l.get('center'),(list,tuple)) and len(l['center'])>=2 and abs(float(l['center'][0])*W-scx)<.01:
                        l['center']=[float(l['center'][0])+dx/W,float(l['center'][1])]; changed=True
                    if changed: moved.append(str(l.get('id') or l.get('name')))
                if moved:
                    items.append({'action':'shift-sun-out-of-figure-occlusion','layer':str(layers[disc_i].get('id') or layers[disc_i].get('name')),'from_x':scx,'to_x':newx,'dx':dx,'shifted_layers':moved})
                    # new disc index not relevant elsewhere
    report={'applied':bool(items),'items':items}
    return out,report
