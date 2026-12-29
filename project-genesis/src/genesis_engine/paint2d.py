"""R14 reusable painterly 2D figure renderer (renderer:"paint2d").
Uses caller-supplied skeleton geometry only; no fixed character or prompt.
This is a local painter (polygon ribbons, flat value facets, grouped hair,
collar, folds, restrained local strokes/rim light), not a global filter.
"""
from __future__ import annotations
import math, json
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from .figure import _cov_capsule, _cov_capsule_taper, _cov_ellipse
from .color import parse_color_rgba


def _ell(xx, yy, c, rx, ry, rot=0.0, aa=1.0):
    dx = xx-c[0]; dy = yy-c[1]
    if rot:
        cq, sq = math.cos(rot), math.sin(rot)
        dx, dy = dx*cq + dy*sq, -dx*sq + dy*cq
    q = np.sqrt((dx/max(rx,1e-6))**2 + (dy/max(ry,1e-6))**2)
    return np.clip(.5 - (q-1)*min(rx,ry)/max(aa,1e-6), 0, 1)


def _mask_stroke(W, H, pts, width, blur=.6):
    im = Image.new('L', (W,H), 0); d = ImageDraw.Draw(im)
    p = [(float(x), float(y)) for x,y in pts]
    if len(p) >= 2:
        d.line(p, fill=255, width=max(1,int(round(width))), joint='curve')
        r = max(1.0, width*.5)
        for x,y in (p[0],p[-1]): d.ellipse((x-r,y-r,x+r,y+r), fill=255)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float64)/255.0


def _poly_mask(W, H, pts, blur=.7):
    im = Image.new('L', (W,H), 0); ImageDraw.Draw(im).polygon([(float(x),float(y)) for x,y in pts], fill=255)
    if blur > 0: im = im.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(im, dtype=np.float64)/255.0


def _mix(a, b, t):
    return np.asarray(a,float)*(1-t) + np.asarray(b,float)*t


def _shift2(a, dx, dy):
    out = np.zeros_like(a)
    H,W = a.shape[:2]; x=int(round(dx)); y=int(round(dy))
    x0=max(0,x); x1=min(W,W+x); y0=max(0,y); y1=min(H,H+y)
    if x1>x0 and y1>y0: out[y0:y1,x0:x1] = a[y0-y:y1-y, x0-x:x1-x]
    return out


_BRUSH_PRIOR = None

def _stroke_angles(n, rng):
    """Optional R14 learned local-orientation prior (weights fitted on R13 practice pixels).
    Experimental only: held-out gain over global baseline was not robust."""
    global _BRUSH_PRIOR
    if _BRUSH_PRIOR is None:
        from pathlib import Path
        p=Path(__file__).resolve().parents[2] / 'data' / 'round14_stroke_prior.json'
        _BRUSH_PRIOR=json.loads(p.read_text())
    w=np.asarray(_BRUSH_PRIOR['weights'],float); w=w/w.sum(); k=rng.choice(len(w),size=n,p=w)
    return [((i+.5)*math.pi/len(w)+rng.uniform(-.10,.10)) for i in k]

class _Fig:
    def __init__(self, ctx):
        self.ctx=ctx; self.W=ctx.width; self.H=ctx.height; self.xx=ctx.xx; self.yy=ctx.yy
        self.prem=np.zeros((self.H,self.W,3),float); self.acc=np.zeros((self.H,self.W),float)
    def put(self, cov, rgb, opacity=1.0):
        a=np.clip(cov*opacity,0,1); r=np.asarray(rgb,float)[None,None,:]
        self.prem = r*a[...,None] + self.prem*(1-a[...,None]); self.acc = a + self.acc*(1-a)
    def shade(self, cov, rgb, opacity=1.0): self.put(cov,rgb,opacity)
    def result(self):
        src=self.prem/np.maximum(self.acc[...,None],1e-9)
        return np.clip(src,0,1),np.clip(self.acc,0,1)

def _gcol(g,k): return np.asarray(g['colors'][k]['rgb'],float)

def _herr(g,reason):
    errs=g.setdefault('_hold_errors',[])
    if reason not in errs: errs.append(reason)

# Round53 experimental hold-hand rule, enabled only by figure.paintHoldFit.
# Ratios are rough silhouette measurements from the verified R49 Met reference
# (left hand at a box corner): palm/back width ~1.8 wrist diameters, exposed
# finger length ~1.5-1.7 wrist diameters. They are experiment priors, not
# claimed anatomical constants.
_HOLD_FIT_FOREARM_TAPER = .56
_HOLD_FIT_PALM_PER_WRIST = 1.80
_HOLD_FIT_PALM_WIDTH_UNITS = 2.44  # full width of the 1.22*hr palm ellipse

# Round55 experimental force-surface hold hands, enabled only by
# figure.paintHoldForce. R53 uses a fixed upright-finger template for both
# support_bottom and wrap_corner; this variant derives the palm face, finger
# curl and local thumb reach from the target's bottom/side force surface.
# It does not read prompt/layer/figure names and leaves paintHoldFit untouched.
def _force_hold_hand(g,side,W,H,wr,el,x0,y0,x1,y1,hr,hr0,wrist_r,mode,n,ax,ay,cfg):
    th=str(cfg.get('thumb_side','')).lower()
    if th not in ('left','right'):
        th='left' if (ax-x0)<(x1-ax) else 'right'
    ts=-1 if th=='left' else 1
    fd=(wr[0]-el[0],wr[1]-el[1]); fl=max(1e-9,math.hypot(*fd)); ux,uy=fd[0]/fl,fd[1]/fl
    max_reach=1.55*hr
    reach_clamped=False; surface_clamped=False
    corner=None; axis='up'
    if mode=='support_bottom':
        # Palm face lies along the bottom force surface; fingers curl up over
        # the front face. The palm may slide along the bottom edge to stay
        # within wrist reach, but finger length never depends on anchor edge.
        palm_rx=1.12*hr; palm_ry=.44*hr; palm_rot=0.0
        desired_x=min(max(ax,x0+palm_rx*.92),x1-palm_rx*.92)
        surface_clamped=abs(desired_x-ax)>1e-6
        pcx=desired_x; pcy=y1-.04*hr
        if math.hypot(pcx-wr[0],pcy-wr[1])>max_reach:
            reach_clamped=True
            allow=math.sqrt(max(0.0,max_reach*max_reach-(pcy-wr[1])**2))
            if allow>0.0: pcx=min(max(pcx,wr[0]-allow),wr[0]+allow)
            else: pcx=wr[0]
            pcx=min(max(pcx,x0+palm_rx*.92),x1-palm_rx*.92)
        palm=(pcx,pcy)
        units=[1.70,2.08,1.98,1.55] if n==4 else [1.76,2.02,1.62]
        raw=[v*hr for v in units]; hobj=y1-y0
        max_len=max(1.0*hr,min(2.10*hr,hobj*.68))
        lens=[min(v,max_len) for v in raw]; finger_cap=any(v>max_len+1e-9 for v in raw)
        sp=hr*(.50 if n==4 else .58)
        fingers=[]
        for i,L in enumerate(lens):
            off=(i-(n-1)/2)*sp; fx=pcx+off
            lean=(i-(n-1)/2)*.055*hr; curl=-ts*.16*hr
            base=(fx,y1+.08*hr); mid=(fx+lean*.35+curl*.30,y1-L*.56); tip=(fx+lean+curl,y1-L)
            fingers.append({'base':base,'mid':mid,'tip':tip,'r0':.29*hr,'r1':.255*hr,'r2':.175*hr,'order':i})
        # Thumb stays local to the palm side / bottom corner; no far-edge hook.
        tx=min(max(pcx+ts*(palm_rx+hr*.20),x0+.35*hr),x1-.35*hr)
        troot=(pcx+ts*palm_rx*.58,pcy+hr*.16)
        tp1=(pcx+ts*(palm_rx+hr*.02),y1+hr*.06)
        tp2=(tx,y1-hr*.34)
        tp3=(pcx+ts*(palm_rx+hr*.10),y1-hr*.72)
        thumb={'path':[troot,tp1,tp2,tp3],'radii':[.44*hr,.37*hr,.31*hr,.23*hr],'nail_at':tp3,'joint':tp2,'rot':0.0}
        contacts=[(pcx,y1-hr*.28),(pcx,y1-hr*.78)]; contact_radius=max(2.0,hr*.62)
        template='support_bottom_vertical_curl'; corner=None; axis='up'
    else:
        cs=str(cfg.get('corner','')).lower()
        if cs not in ('left','right'): cs='left' if (ax-x0)<(x1-ax) else 'right'
        inward=1 if cs=='left' else -1; corner=cs
        corner_x=x0 if cs=='left' else x1
        # Back of hand sits just inside the corner; fingers emerge at the
        # vertical edge and curl horizontally onto the front face. Thumb
        # braces the lower corner locally instead of hooking a far edge.
        palm_rx=.92*hr; palm_ry=.56*hr
        pcy=min(max(ay-.42*hr,y0+1.15*hr),y1-.40*hr)
        pcx=corner_x+inward*1.02*hr
        if math.hypot(pcx-wr[0],pcy-wr[1])>max_reach:
            reach_clamped=True
            dx=wr[0]-pcx; dy=wr[1]-pcy; dd=max(1e-9,math.hypot(dx,dy)); sh=dd-max_reach
            pcx+=dx/dd*sh; pcy+=dy/dd*sh
            pcx=min(max(pcx,corner_x+inward*.72*hr),corner_x+inward*1.35*hr)
            pcy=min(max(pcy,y0+1.15*hr),y1-.40*hr)
        palm=(pcx,pcy); palm_rot=math.atan2(pcy-wr[1],pcx-wr[0])
        units=[1.25,1.52,1.44,1.12] if n==4 else [1.30,1.58,1.46]
        raw=[v*hr for v in units]
        max_len=max(.9*hr,min(1.65*hr,(x1-x0)-.45*hr))
        lens=[min(v,max_len) for v in raw]; finger_cap=any(v>max_len+1e-9 for v in raw)
        sp=hr*(.64 if n==4 else .70); span=(n-1)*sp*.5
        cy=min(max(pcy,y0+span+.35*hr),y1-span-.20*hr)
        fingers=[]
        for i,L in enumerate(lens):
            off=(i-(n-1)/2)*sp; fy=cy+off
            base=(corner_x+inward*.06*hr,fy); mid=(corner_x+inward*L*.52,fy-hr*.09); tip=(corner_x+inward*L,fy+hr*.02)
            fingers.append({'base':base,'mid':mid,'tip':tip,'r0':.31*hr,'r1':.275*hr,'r2':.19*hr,'order':i})
        troot=(pcx+inward*palm_rx*.72,pcy+palm_ry*.55)
        tp1=(corner_x+inward*1.78*hr,y1-.30*hr)
        tp2=(corner_x+inward*1.98*hr,y1-.66*hr)
        tp3=(corner_x+inward*1.86*hr,y1-.96*hr)
        thumb={'path':[troot,tp1,tp2,tp3],'radii':[.43*hr,.36*hr,.30*hr,.22*hr],'nail_at':tp3,'joint':tp2,'rot':math.pi/2}
        contacts=[(corner_x+inward*.70*hr,cy),(corner_x+inward*1.10*hr,min(y1-.30*hr,cy+.55*hr))]
        contact_radius=max(2.0,hr*.62); template=f'wrap_corner_{cs}_side_curl'; axis=f'side_{cs}'
    dist=max(1e-9,math.hypot(palm[0]-wr[0],palm[1]-wr[1]))
    carpal_len=min(wrist_r*.62,dist*.30)
    carpal=(wr[0]+ux*carpal_len,wr[1]+uy*carpal_len)
    vx=wr[0]-palm[0]; vy=wr[1]-palm[1]; vd=max(1e-9,math.hypot(vx,vy))
    if mode=='support_bottom':
        heel=(palm[0]+vx/vd*palm_rx*.55,palm[1]+vy/vd*palm_ry*.55)
        bridge_r1=max(wrist_r*.62,palm_ry*1.05)
    else:
        c,s=math.cos(palm_rot),math.sin(palm_rot)
        lx=vx/vd*c+vy/vd*s; ly=-vx/vd*s+vy/vd*c
        ell_r=1.0/math.sqrt((lx/max(palm_rx,1e-6))**2+(ly/max(palm_ry,1e-6))**2)
        heel=(palm[0]+vx/vd*ell_r*.55,palm[1]+vy/vd*ell_r*.55)
        bridge_r1=max(wrist_r*.62,palm_ry*.95)
    bridge_r0=wrist_r*.98
    tip_thumb=thumb['path'][-1]
    tlen=sum(math.hypot(thumb['path'][i+1][0]-thumb['path'][i][0],thumb['path'][i+1][1]-thumb['path'][i][1]) for i in range(len(thumb['path'])-1))
    fgeo={'palm':(palm[0],palm[1],palm_rx,palm_ry,palm_rot),'palm_rx':palm_rx,'palm_ry':palm_ry,'fingers':fingers,'thumb':thumb,'carpal':carpal,'heel':heel,'forearm_dir':(ux,uy)}
    fm={'mode':mode,'template':template,'corner':corner,'thumb_side':th,'finger_count':n,'hand_unit_px':round(hr,2),'wrist_diameter_px':round(2*wrist_r,2),
        'anchor_input_px':[round(ax,2),round(ay,2)],'palm_center_px':[round(palm[0],2),round(palm[1],2)],
        'palm_width_px':round(2*palm_rx,2),'palm_height_px':round(2*palm_ry,2),'palm_aspect':round(palm_rx/palm_ry,3),'palm_rotation_deg':round(math.degrees(palm_rot),1),
        'finger_axis':axis,'finger_lengths_px':[round(v,2) for v in lens],'finger_max_px':round(max(lens),2),'finger_lengths_per_wrist':[round(v/(2*wrist_r),3) for v in lens],'finger_cap_applied':bool(finger_cap),
        'wrist_px':[round(wr[0],2),round(wr[1],2)],'elbow_px':[round(el[0],2),round(el[1],2)],'wrist_palm_distance_px':round(dist,2),'wrist_palm_max_reach_px':round(max_reach,2),
        'reach_clamped':bool(reach_clamped),'surface_clamped':bool(surface_clamped),'palm_to_anchor_px':round(math.hypot(palm[0]-ax,palm[1]-ay),2),
        'thumb_tip_px':[round(tip_thumb[0],2),round(tip_thumb[1],2)],'thumb_tip_rise_px':round(y1-tip_thumb[1],2),'thumb_path_length_px':round(tlen,2),'thumb_tip_to_wrist_px':round(math.hypot(tip_thumb[0]-wr[0],tip_thumb[1]-wr[1]),2),
        'contact_points_px':[[round(p[0],2),round(p[1],2)] for p in contacts],'contact_radius_px':round(contact_radius,2),'bridge_start_radius_px':round(bridge_r0,2),'bridge_end_radius_px':round(bridge_r1,2)}
    return {'wr':wr,'el':el,'hr':hr,'x0':x0,'y0':y0,'x1':x1,'y1':y1,'ax':ax,'ay':ay,'n':n,'sp':sp,'thumb':th,'mode':mode,'fit':None,
            'palm':palm,'carpal':carpal,'forearm_dir':(ux,uy),'bridge_r0':bridge_r0,'bridge_r1':bridge_r1,'force':fm,'force_geo':fgeo}

def _hold_hand(g,side,W,H):
    hold=g.get('hold') if isinstance(g.get('hold'),dict) else None
    if not hold: return None
    hands=hold.get('hands') if isinstance(hold.get('hands'),dict) else {}
    if not str(hold.get('object','') or '').strip(): _herr(g,'hold_missing_object'); return None
    if not hands: _herr(g,'hold_no_hands'); return None
    cfg=hands.get(side)
    if not isinstance(cfg,dict): return None
    P={k:(v[0]*W,v[1]*H) for k,v in g['joints'].items()}
    R={k:float(v)*H for k,v in g['radii'].items()}
    wr=P.get('wrist_'+side); el=P.get('elbow_'+side)
    b=hold.get('bounds')
    if not wr or not (isinstance(b,(list,tuple)) and len(b)>=4): _herr(g,'invalid_bounds'); return None
    try: x0,y0,x1,y1=float(b[0])*W,float(b[1])*H,float(b[2])*W,float(b[3])*H
    except Exception: _herr(g,'invalid_bounds'); return None
    if not all(math.isfinite(v) for v in (x0,y0,x1,y1)) or x1<=x0 or y1<=y0: _herr(g,'invalid_bounds'); return None
    hr0=max(4.0,float(R.get('hand',.022*H)))
    fit_on=bool(g.get('hold_fit')); force_on=bool(g.get('hold_force'))
    wrist_r=max(2.0,float(R.get('forearm',.028*H))*_HOLD_FIT_FOREARM_TAPER)
    D=2.0*wrist_r
    hr_ref=max(4.0,_HOLD_FIT_PALM_PER_WRIST*D/_HOLD_FIT_PALM_WIDTH_UNITS)
    hr=hr_ref if (fit_on or force_on) else hr0
    mode=str(cfg.get('mode','support_bottom')).lower()
    if mode not in ('support_bottom','wrap_corner'): _herr(g,'invalid_mode'); return None
    n=4 if int(cfg.get('fingers',4))>=4 else 3
    contact_cap=False
    a=cfg.get('anchor')
    if isinstance(a,(list,tuple)) and len(a)>=2:
        try: ax,ay=float(a[0])*W,float(a[1])*H
        except Exception: _herr(g,'invalid_anchor'); return None
        if not (math.isfinite(ax) and math.isfinite(ay)): _herr(g,'invalid_anchor'); return None
        if not (x0-hr*.65 <= ax <= x1+hr*.65 and y0-hr*.65 <= ay <= y1+hr*.65):
            _herr(g,'anchor_outside_object'); return None
    elif mode=='wrap_corner': ax=x0 if str(cfg.get('corner','left')).lower()=='left' else x1; ay=y1
    else: ax=min(max(wr[0],x0+2.2*hr),x1-2.2*hr); ay=y1
    if force_on:
        return _force_hold_hand(g,side,W,H,wr,el,x0,y0,x1,y1,hr,hr0,wrist_r,mode,n,ax,ay,cfg)
    # Contact point bounds: the fitted palm may not be wider than the target
    # span available around the actual contact (5% corner-wrap tolerance).
    if fit_on:
        avail0=max(0.0,min(ax-x0,x1-ax))
        hr_contact=max(8.0,min(hr_ref,2.0*avail0*1.05/_HOLD_FIT_PALM_WIDTH_UNITS))
        if hr_contact<hr:
            hr=hr_contact; contact_cap=True
    ay=min(max(ay,y0+hr*1.5),y1+hr*.35)
    sp=hr*(.52 if n==4 else .62); half=(n-1)*sp*.5
    ax=min(max(ax,x0+half+hr*.52),x1-half-hr*.52)
    th=str(cfg.get('thumb_side','')).lower()
    if th not in ('left','right'): th='left' if (ax-x0)<(x1-ax) else 'right'
    hp={'wr':wr,'el':el,'hr':hr,'x0':x0,'y0':y0,'x1':x1,'y1':y1,'ax':ax,'ay':ay,'n':n,'sp':sp,'thumb':th,'mode':mode,'fit':None}
    if fit_on:
        dx=wr[0]-el[0]; dy=wr[1]-el[1]; nn=max(1e-9,math.hypot(dx,dy))
        ux,uy=dx/nn,dy/nn
        palm=(ax,ay+hr*.36)
        dist=max(1e-9,math.hypot(palm[0]-wr[0],palm[1]-wr[1]))
        carpal_len=min(wrist_r*.90,dist*.55)
        carpal=(wr[0]+ux*carpal_len,wr[1]+uy*carpal_len)
        bridge_r0=wrist_r
        bridge_r1=min(hr*.72,wrist_r*1.25)
        # Finger lengths from the wrist-diameter rule, then clipped by the
        # contact point's vertical room inside the target bounds.
        units=[1.95,2.35,2.25,1.72] if n==4 else [1.95,2.3,1.85]
        lens=[v*hr for v in units]
        max_len=max(hr*1.2,ay-y0-hr*.25)
        reach_cap=any(v*hr>max_len+1e-9 for v in units)
        lens=[min(v,max_len) for v in lens]
        avail=max(0.0,min(ax-x0,x1-ax))
        hp.update({'palm':palm,'carpal':carpal,'forearm_dir':(ux,uy),'lens':lens,
                   'bridge_r0':bridge_r0,'bridge_r1':bridge_r1,
                   'fit':{'wrist_diameter_px':round(D,2),'wrist_radius_px':round(wrist_r,2),
                          'forearm_dir':[round(ux,4),round(uy,4)],'carpal_extension_px':round(carpal_len,2),
                          'bridge_start_radius_px':round(bridge_r0,2),'bridge_end_radius_px':round(bridge_r1,2),
                          'palm_width_px':round(hr*_HOLD_FIT_PALM_WIDTH_UNITS,2),
                          'palm_width_target_px':round(hr_ref*_HOLD_FIT_PALM_WIDTH_UNITS,2),
                          'palm_width_per_wrist':round(hr*_HOLD_FIT_PALM_WIDTH_UNITS/D,3),
                          'finger_lengths_px':[round(v,2) for v in lens],
                          'finger_lengths_per_wrist':[round(v/D,3) for v in lens],
                          'contact_anchor_px':[round(ax,2),round(ay,2)],
                          'contact_span_px':round(2.0*avail,2),
                          'contact_cap_applied':bool(contact_cap),'reach_cap_applied':bool(reach_cap),
                          'palm_center_px':[round(palm[0],2),round(palm[1],2)],
                          'wrist_px':[round(wr[0],2),round(wr[1],2)],
                          'elbow_px':[round(el[0],2),round(el[1],2)],
                          'hand_unit_default_px':round(hr0,2),'hand_unit_fit_px':round(hr,2)}})
    return hp

def _put_force_base(f,g,hp):
    skin=_gcol(g,'skin'); sh=_mix(skin,[.30,.16,.12],.38)
    geo=hp['force_geo']; px,py,rx,ry,rot=geo['palm']; wr=hp['wr']; carpal=geo['carpal']; heel=geo['heel']; u=geo['forearm_dir']
    f.put(_ell(f.xx,f.yy,(px,py),rx,ry,rot),skin)
    hx=(heel[0]-px)*.42; hy=(heel[1]-py)*.42
    f.put(_ell(f.xx,f.yy,(px+hx,py+hy+ry*.16),rx*.78,ry*.38,rot),sh,.24)
    # Draw the carpal neck over the palm so wrist -> heel -> palm reads as one
    # continuous silhouette instead of a detached palm blob.
    f.put(_cov_capsule_taper(f.xx,f.yy,wr,carpal,hp['bridge_r0']*.98,hp['bridge_r0']),skin)
    f.put(_cov_capsule_taper(f.xx,f.yy,carpal,heel,hp['bridge_r0'],hp['bridge_r1']),skin)
    # soft shade along the lower edge of the wrist bridge
    pnx=-u[1]; pny=u[0]; m0=(wr[0]*.45+heel[0]*.55+pnx*hp['bridge_r0']*.40,wr[1]*.45+heel[1]*.55+pny*hp['bridge_r0']*.40)
    m1=(wr[0]*.72+heel[0]*.28+pnx*hp['bridge_r0']*.34,wr[1]*.72+heel[1]*.28+pny*hp['bridge_r0']*.34)
    f.put(_cov_capsule_taper(f.xx,f.yy,m0,m1,hp['bridge_r1']*.16,hp['bridge_r0']*.18),sh,.30)
    cp=(carpal[0]-u[0]*hp['bridge_r0']*.12,carpal[1]-u[1]*hp['bridge_r0']*.12)
    f.put(_ell(f.xx,f.yy,cp,hp['bridge_r0']*.62,hp['bridge_r0']*.14,math.atan2(u[1],u[0])+math.pi/2),sh,.30)
    if hp.get('mode')=='wrap_corner':
        # soft dorsal plane along wrist -> knuckles
        f.put(_ell(f.xx,f.yy,(px-(heel[0]-px)*.22,py-(heel[1]-py)*.22),rx*.58,ry*.30,rot),_mix(skin,[1,.9,.75],.35),.25)

def _draw_force_front(f,g,hp):
    skin=_gcol(g,'skin'); sh=_mix(skin,[.30,.16,.12],.38); nail=_mix(skin,[1,.93,.82],.55); shadow=np.array([.08,.05,.04])
    h=hp['hr']; geo=hp['force_geo']; fingers=geo['fingers']; thumb=geo['thumb']; mode=hp['mode']; ts=-1 if hp['thumb']=='left' else 1
    # contact shadows first
    for fi in fingers:
        off=(.14*h,.06*h) if mode=='support_bottom' else (.07*h,.11*h)
        b=(fi['base'][0]+off[0],fi['base'][1]+off[1]); m=(fi['mid'][0]+off[0],fi['mid'][1]+off[1]); t=(fi['tip'][0]+off[0],fi['tip'][1]+off[1])
        f.put(_cov_capsule_taper(f.xx,f.yy,b,m,fi['r0']*.9,fi['r1']*.9),shadow,.14)
        f.put(_cov_capsule_taper(f.xx,f.yy,m,t,fi['r1']*.85,fi['r2']*.85),shadow,.14)
    order=sorted(range(len(fingers)),key=lambda i:-math.hypot(fingers[i]['tip'][0]-fingers[i]['base'][0],fingers[i]['tip'][1]-fingers[i]['base'][1])) if mode=='support_bottom' else list(range(len(fingers)))
    for i in order:
        fi=fingers[i]; b,m,t=fi['base'],fi['mid'],fi['tip']
        rotf=math.atan2(t[1]-m[1],t[0]-m[0]); perp=rotf+math.pi/2
        f.put(_cov_capsule_taper(f.xx,f.yy,b,m,fi['r0'],fi['r1']),skin)
        f.put(_cov_capsule_taper(f.xx,f.yy,m,t,fi['r1'],fi['r2']),skin)
        f.put(_ell(f.xx,f.yy,t,fi['r1']*.94,fi['r1']*.80,rotf),skin)
        # underside edge shade, knuckle fold and nail
        ox=math.cos(perp)*fi['r1']*.52; oy=math.sin(perp)*fi['r1']*.52
        f.put(_cov_capsule_taper(f.xx,f.yy,(b[0]+ox,b[1]+oy),(m[0]+ox,m[1]+oy),fi['r0']*.12,fi['r1']*.13),sh,.30)
        f.put(_ell(f.xx,f.yy,m,fi['r1']*1.01,fi['r1']*.17,perp),sh,.46)
        un=max(1e-9,math.hypot(t[0]-m[0],t[1]-m[1])); ux,uy=(t[0]-m[0])/un,(t[1]-m[1])/un
        nc=(t[0]-ux*fi['r2']*.32,t[1]-uy*fi['r2']*.32)
        f.put(_ell(f.xx,f.yy,nc,max(h*.085,fi['r2']*.56),max(h*.075,fi['r2']*.43),rotf),nail,.88)
    # thumb: short local hook/brace; drawn in front so opposition reads
    path=thumb['path']; radii=thumb['radii']
    toff=(.10*h,.09*h) if mode=='support_bottom' else (.05*h,.11*h)
    for i in range(len(path)-1):
        a=(path[i][0]+toff[0],path[i][1]+toff[1]); b=(path[i+1][0]+toff[0],path[i+1][1]+toff[1])
        f.put(_cov_capsule_taper(f.xx,f.yy,a,b,radii[i]*.78,radii[i+1]*.78),shadow,.16)
    f.put(_ell(f.xx,f.yy,path[0],radii[0]*.88,radii[0]*.78,0),skin)
    for i in range(len(path)-1):
        f.put(_cov_capsule_taper(f.xx,f.yy,path[i],path[i+1],radii[i],radii[i+1]),skin)
    tip=path[-1]; prev=path[-2]; rot_t=math.atan2(tip[1]-prev[1],tip[0]-prev[0])
    f.put(_ell(f.xx,f.yy,tip,radii[-1]*1.05,radii[-1]*.88,rot_t),skin)
    # joint fold + nail
    j=thumb['joint']; jr=radii[min(2,len(radii)-1)]
    f.put(_ell(f.xx,f.yy,j,jr*.92,jr*.18,rot_t+math.pi/2),sh,.42)
    ut=max(1e-9,math.hypot(tip[0]-prev[0],tip[1]-prev[1])); ux,uy=(tip[0]-prev[0])/ut,(tip[1]-prev[1])/ut
    nc=(tip[0]-ux*radii[-1]*.34,tip[1]-uy*radii[-1]*.34)
    f.put(_ell(f.xx,f.yy,nc,radii[-1]*.58,radii[-1]*.42,rot_t),nail,.86)

def _put_hold_base(f,g,side,hp):
    if hp.get('force'): return _put_force_base(f,g,hp)
    skin=_gcol(g,'skin'); sh=_mix(skin,[.30,.16,.12],.38); hr=hp['hr']; wr=hp['wr']; ax,ay=hp['ax'],hp['ay']; n=hp['n']; sp=hp['sp']; ts=-1 if hp['thumb']=='left' else 1
    palm=hp.get('palm') or (ax,ay+hr*.36)
    if hp.get('fit'):
        carpal=hp['carpal']; ux,uy=hp['forearm_dir']
        f.put(_cov_capsule_taper(f.xx,f.yy,wr,carpal,hp['bridge_r0']*.98,hp['bridge_r0']),skin)
        f.put(_cov_capsule_taper(f.xx,f.yy,carpal,palm,hp['bridge_r0'],hp['bridge_r1']),skin)
    else:
        f.put(_cov_capsule_taper(f.xx,f.yy,wr,palm,hr*.78,hr*1.02),skin)
    f.put(_ell(f.xx,f.yy,palm,hr*1.22,hr*.62,0),skin)
    f.put(_ell(f.xx,f.yy,(palm[0],palm[1]+hr*.27),hr*1.02,hr*.26,0),sh,.30)
    f.put(_ell(f.xx,f.yy,(wr[0]+(palm[0]-wr[0])*.33,wr[1]+(palm[1]-wr[1])*.33),hr*.55,hr*.24,math.atan2(palm[1]-wr[1],palm[0]-wr[0])),sh,.32)
    if hp.get('fit'):
        # wrist crease perpendicular to the incoming forearm, at the carpal neck
        cp=(hp['carpal'][0]-hp['forearm_dir'][0]*hp['bridge_r0']*.15,hp['carpal'][1]-hp['forearm_dir'][1]*hp['bridge_r0']*.15)
        f.put(_ell(f.xx,f.yy,cp,hp['bridge_r0']*.68,hp['bridge_r0']*.16,math.atan2(hp['forearm_dir'][1],hp['forearm_dir'][0])+math.pi/2),sh,.28)
    for i in range(n):
        off=(i-(n-1)/2)*sp
        f.put(_cov_capsule_taper(f.xx,f.yy,(ax+off*.9,ay+hr*.26),(ax+off,ay-hr*.14),hr*.27,hr*.24),skin)
    f.put(_ell(f.xx,f.yy,(ax+ts*hr*1.5,ay+hr*.30),hr*.55,hr*.34,0),skin)

def _draw_hold_front(f,g,hp):
    if hp.get('force'): return _draw_force_front(f,g,hp)
    skin=_gcol(g,'skin'); sh=_mix(skin,[.30,.16,.12],.38); nail=_mix(skin,[1,.93,.82],.55)
    hr=hp['hr']; ax,ay=hp['ax'],hp['ay']; n=hp['n']; sp=hp['sp']; x0=hp['x0']; x1=hp['x1']; ts=-1 if hp['thumb']=='left' else 1
    offs=[(i-(n-1)/2)*sp for i in range(n)]; half=(n-1)*sp*.5
    lens=hp.get('lens') if hp.get('fit') else ([1.95,2.35,2.25,1.72] if n==4 else [1.95,2.3,1.85])
    lens_px=lens if hp.get('fit') else [v*hr for v in lens]
    # soft cast shadows on the front face
    for i,off in enumerate(offs):
        x=ax+off; ln=lens_px[i]; f.put(_cov_capsule_taper(f.xx,f.yy,(x+ts*hr*.14,ay-ln*.30),(x+ts*hr*.22,ay-ln*.95),hr*.30,hr*.20),np.array([.08,.05,.04]),.20)
    for i,off in enumerate(offs):
        x=ax+off; ln=lens_px[i]; lean=(off/half if half else 0)*hr*.10
        base=(x,ay+hr*.38); mid=(x+lean*.45,ay-ln*.55); tip=(x+lean,ay-ln)
        f.put(_cov_capsule_taper(f.xx,f.yy,base,mid,hr*.30,hr*.255),skin)
        f.put(_cov_capsule_taper(f.xx,f.yy,mid,tip,hr*.26,hr*.17),skin)
        f.put(_ell(f.xx,f.yy,(tip[0],tip[1]+hr*.02),hr*.205,hr*.25,0),skin)
        f.put(_cov_capsule_taper(f.xx,f.yy,(x-hr*.24,ay-hr*.62),(x+hr*.24,ay-hr*.58),hr*.035,hr*.03),sh,.65)
        f.put(_ell(f.xx,f.yy,(tip[0],tip[1]-hr*.04),hr*.135,hr*.175,0),nail,.9)
    for j in range(n-1):
        xm=ax+(j-(n-2)/2)*sp
        f.put(_cov_capsule_taper(f.xx,f.yy,(xm,ay+hr*.22),(xm+hr*.05,ay-hr*1.0),hr*.055,hr*.036),sh,.38)
    if ts<0:
        path=[(ax-sp*.55,ay+hr*.12),(x0-hr*.15,ay-hr*.15),(x0-hr*.45,ay-hr*.85),(x0-hr*.25,ay-hr*1.45),(x0+hr*.35,ay-hr*1.65)]
    else:
        path=[(ax+sp*.55,ay+hr*.12),(x1+hr*.15,ay-hr*.15),(x1+hr*.45,ay-hr*.85),(x1+hr*.25,ay-hr*1.45),(x1-hr*.35,ay-hr*1.65)]
    for i in range(len(path)-1): f.put(_cov_capsule_taper(f.xx,f.yy,path[i],path[i+1],hr*.42,hr*.34),sh,.35)
    for i in range(len(path)-1): f.put(_cov_capsule_taper(f.xx,f.yy,path[i],path[i+1],hr*.34,hr*.27),skin)
    tip=path[-1]; f.put(_ell(f.xx,f.yy,tip,hr*.34,hr*.30,0),skin); f.put(_ell(f.xx,f.yy,(tip[0]+ts*hr*.04,tip[1]-hr*.05),hr*.18,hr*.15,0),nail,.88)
    f.put(_cov_capsule_taper(f.xx,f.yy,(path[1][0]-hr*.2,path[1][1]+hr*.25),(path[1][0]+hr*.05,path[1][1]-hr*.2),hr*.035,hr*.03),sh,.6)

def render_hold_overlay(spec,ctx,geometry=None):
    """Front-hand RGBA overlay plus per-hand support contact samples."""
    g=geometry or getattr(ctx,'_last_figure_geometry',None)
    if not g or not isinstance(g.get('hold'),dict): return None
    W,H=ctx.width,ctx.height; f=_Fig(ctx); drew=False; contacts=[]; radii=[]; fits=[]; forces=[]
    for s in ('l','r'):
        hp=_hold_hand(g,s,W,H)
        if hp:
            _draw_hold_front(f,g,hp); drew=True
            if hp.get('force'):
                fr=hp['force']; contacts.append([tuple(p) for p in fr['contact_points_px']]); radii.append(float(fr['contact_radius_px'])); forces.append({'side':s,**fr})
            else:
                contacts.append([(hp['ax'],hp['ay']-hp['hr']*.55),(hp['ax'],hp['ay']-hp['hr']*1.2)])
                radii.append(max(2.0,hp['hr']*.6))
                if hp.get('fit'): fits.append({'side':s,**hp['fit']})
    if not drew: return None
    src,a=f.result(); info={'contacts':contacts,'radii':radii}
    if fits: info['fit']=fits
    if forces: info['force']=forces
    return src,a,info


def render_painted_figure(spec, ctx, geometry=None, guide=None):
    """Paint one figure from the same numeric skeleton/radii used by legacy 2D.
    Optional guide = {'luma': HxW array, 'alpha': HxW array} from an actual
    Blender reference render: it shifts the flat facet balance only; silhouette,
    colors and all final pixels are painted here in 2D."""
    g = geometry or getattr(ctx,'_last_figure_geometry',None)
    if not g: raise ValueError('paint2d needs geometry')
    W,H=ctx.width,ctx.height
    P={k:(v[0]*W,v[1]*H) for k,v in g['joints'].items()}
    R={k:float(v)*H for k,v in g['radii'].items()}
    C=g['colors']; calpha={k:float(v['alpha']) for k,v in C.items()}
    def col(k): return np.asarray(C[k]['rgb'],float)
    facing=str(g.get('facing','right')).lower(); back = facing=='back'
    hold_hands={s:_hold_hand(g,s,W,H) for s in ('l','r')}
    f=_Fig(ctx); xx=f.xx; yy=f.yy
    # Direction/light choices are generic; per-figure can be tuned via paintLight.
    L=spec.get('paintLight') if isinstance(spec.get('paintLight'),(list,tuple)) and len(spec['paintLight'])>=2 else [-.50,-.78]
    lv=np.asarray(L,float); lv/=max(1e-9,np.linalg.norm(lv))
    rng=np.random.default_rng(1400 + sum(ord(c) for c in str(spec.get('id') or spec.get('name') or 'figure')))
    skin,shirt,pants,hair,shoe,belt=col('skin'),col('shirt'),col('pants'),col('hair'),col('shoe'),col('belt')
    # background-less, frontal-ish light; derived tones keep caller's hues
    shirt_sh=_mix(shirt,[.05,.09,.14],.52); shirt_hi=_mix(shirt,[1.0,.82,.62],.33)
    pants_sh=_mix(pants,[.04,.06,.09],.5); pants_hi=_mix(pants,[.70,.62,.55],.25)
    skin_sh=_mix(skin,[.30,.16,.12],.38); hair_hi=_mix(hair,[.66,.44,.30],.47); hair_sh=_mix(hair,[.02,.02,.03],.4)
    # ---- legs (under top) + small heel/shoe ----
    def leg(side):
        hip=P.get('hip_'+side); knee=P.get('knee_'+side); ankle=P.get('ankle_'+side)
        if hip and knee: f.put(_cov_capsule_taper(xx,yy,hip,knee,R['thigh']*1.02,R['thigh']*.78),pants)
        if knee and ankle: f.put(_cov_capsule_taper(xx,yy,knee,ankle,R['shin']*.86,R['shin']*.58),pants)
        if ankle:
            s=1 if facing!='left' else -1
            f.put(_ell(xx,yy,ankle,R['foot']*.62,R['foot']*.43),shoe)
            f.put(_cov_capsule_taper(xx,yy,ankle,(ankle[0]+s*R['foot']*.45,ankle[1]+R['foot']*.22),R['foot']*.52,R['foot']*.26),shoe)
    for s in ('l','r'): leg(s)
    # ---- torso shirt silhouette (soft shoulder yoke + waist drape) ----
    chest=P['chest']; pelvis=P['pelvis']; neck=P.get('neck',chest)
    # Keep the visible neck short instead of a long pipe when the input skeleton
    # leaves a large gap between head mass and shoulder line.
    neck=(neck[0], min(neck[1], P['head'][1]+R['head']*1.02))
    waist=(chest[0]+(pelvis[0]-chest[0])*.67,chest[1]+(pelvis[1]-chest[1])*.67)
    rw=max(R['chest']*.82,R['pelvis']*.86)
    # ---- connected pelvis/hip/crotch block (drawn before shirt; legs union with it) ----
    hip_l=P.get('hip_l'); hip_r=P.get('hip_r')
    hip_half=(abs(hip_r[0]-hip_l[0])*.5+R['hip']*.95) if (hip_l and hip_r) else R['pelvis']*1.25
    hip_width=hip_half*1.90
    # waistband pants below the shirt hem; covers crotch and joins both thighs
    pants_pts=[(chest[0]-rw*.93,waist[1]),(chest[0]+rw*.93,waist[1]),(chest[0]+hip_half,pelvis[1]),
               (chest[0]+hip_half*.87,pelvis[1]+R['pelvis']*.45),(chest[0]+hip_half*.18,pelvis[1]+R['pelvis']*.60),
               (chest[0]-hip_half*.18,pelvis[1]+R['pelvis']*.60),(chest[0]-hip_half*.87,pelvis[1]+R['pelvis']*.45),
               (chest[0]-hip_half,pelvis[1])]
    pants_m=np.maximum(_poly_mask(W,H,pants_pts,blur=.9),_cov_ellipse(xx,yy,pelvis[0],pelvis[1],R['pelvis']*1.05,R['pelvis']*.72))
    f.put(pants_m,pants)
    # ---- torso outer silhouette: shoulder width tapering via waist to a hip-wide
    # natural shirt hem (flat curve), not a narrow pelvis tail. ----
    sy=chest[1]; py=pelvis[1]; hem_y=chest[1]+(pelvis[1]-chest[1])*.86; waist_y=chest[1]+(pelvis[1]-chest[1])*.54
    waist_w=max(R['chest']*.90,hip_half*.79)
    if 'shoulder_l' in P and 'shoulder_r' in P:
        sl=P['shoulder_l']; sr=P['shoulder_r']; sw=abs(sr[0]-sl[0])*.5; top_y=(sl[1]+sr[1])*.5
        top_half=sw+R['shoulder']*.66
        pts=[(P['shoulder_l'][0]-R['shoulder']*.60,sl[1]),(P['shoulder_r'][0]+R['shoulder']*.60,sr[1]),
             (chest[0]+waist_w,waist_y),(chest[0]+hip_half*.96,hem_y-1),(chest[0]+hip_half*.76,hem_y+R['chest']*.09),
             (chest[0]-hip_half*.76,hem_y+R['chest']*.09),(chest[0]-hip_half*.96,hem_y-1),(chest[0]-waist_w,waist_y)]
    else:
        pts=[(chest[0]-R['chest']*.95,chest[1]),(chest[0]+R['chest']*.95,chest[1]),(chest[0]+hip_half*.94,hem_y),(chest[0]-hip_half*.94,hem_y)]
    shirt_m=np.maximum(_poly_mask(W,H,pts,blur=.9),_cov_ellipse(xx,yy,chest[0],chest[1],R['chest']*1.06,R['chest']*.76))
    shirt_m=np.maximum(shirt_m,_cov_ellipse(xx,yy,chest[0],hem_y,hip_half*.90,R['chest']*.12))
    if 'shoulder_l' in P and 'shoulder_r' in P:
        shirt_m=np.maximum(shirt_m,_cov_capsule(xx,yy,P['shoulder_l'],P['shoulder_r'],R['shoulder']*.88))
        for ss in ('l','r'):
            shirt_m=np.maximum(shirt_m,_cov_capsule_taper(xx,yy,neck,P['shoulder_'+ss],R['trapezius']*.78,R['shoulder']*.83))
        # upper-back yoke between the neck and shoulder blades: fills the V gap
        # left by two separate trapezius tubes (model 'collar breakthrough').
        shirt_m=np.maximum(shirt_m,_cov_capsule_taper(xx,yy,neck,(chest[0],chest[1]+R['chest']*.10),R['neck']*1.65,R['chest']*.68))
    # One continuous sleeve from the rounded shoulder to elbow; unioned before facets.
    sleeve_m=np.zeros((H,W),float)
    for ss in ('l','r'):
        sh=P.get('shoulder_'+ss); el=P.get('elbow_'+ss)
        if sh and el:
            sleeve_m=np.maximum(sleeve_m,_cov_capsule_taper(xx,yy,sh,el,R['upper_arm']*1.13,R['upper_arm']*.73))
            sleeve_m=np.maximum(sleeve_m,_ell(xx,yy,sh,R['shoulder']*.98,R['shoulder']*.93))
    shirt_m=np.maximum(shirt_m,sleeve_m)
    # put shirt then value facets clipped to shirt shape. These are flat bands,
    # not a gradient/global filter.
    f.put(shirt_m,shirt)
    tx=(xx-chest[0])*lv[0]+(yy-chest[1])*lv[1]
    # use quantile thresholds so any figure scale works
    vals=tx[shirt_m>.5]
    if vals.size:
        q1,q2=np.quantile(vals,[.30,.70])
        f.put(shirt_m*(tx<q1),shirt_sh,.36)
        f.put(shirt_m*(tx>q2),shirt_hi,.27)
    # ---- arms: shoulder→elbow (shirt) / elbow→wrist (skin) plus cuffs ----
    for s in ('l','r'):
        sh=P.get('shoulder_'+s); el=P.get('elbow_'+s); wr=P.get('wrist_'+s)
        if not sh or not el: continue
        # sleeves were unioned into shirt_m before faceting; local cuff accent only
        sh,el=P.get('shoulder_'+s),P.get('elbow_'+s)
        cuff=(el[0]*.86+sh[0]*.14, el[1]*.86+sh[1]*.14)
        f.put(_ell(xx,yy,cuff,R['upper_arm']*.68,R['upper_arm']*.22,math.atan2(el[1]-sh[1],el[0]-sh[0])-math.pi/2),shirt_sh,.32)
        if wr:
            f.put(_cov_capsule_taper(xx,yy,el,wr,R['forearm']*.95,R['forearm']*.56),skin)
            # small inner elbow fold accent + forearm plane
            fm=(el[0]*.35+wr[0]*.65, el[1]*.35+wr[1]*.65)
            f.put(_ell(xx,yy,fm,R['forearm']*.55,R['forearm']*.26,math.atan2(wr[1]-el[1],wr[0]-el[0])),skin_sh,.22)
            if hold_hands.get(s):
                _put_hold_base(f,g,s,hold_hands[s])
            else:
                # wrist-hand: palm and three subtly different fingers
                dx,dy=wr[0]-el[0],wr[1]-el[1]; nn=max(1.0,math.hypot(dx,dy)); ux,uy=dx/nn,dy/nn; px,py=-uy,ux; hr=R['hand']
                f.put(_ell(xx,yy,(wr[0]+ux*hr*.50,wr[1]+uy*hr*.50),hr*.90,hr*.56,math.atan2(uy,ux)),skin)
                for i,(off,fl) in enumerate(zip((-.54,-.17,.19,.54),(1.00,1.18,1.15,.90))):
                    a=(wr[0]+ux*hr*.85+px*off*hr,wr[1]+uy*hr*.85+py*off*hr)
                    b=(a[0]+ux*hr*fl,a[1]+uy*hr*fl)
                    f.put(_cov_capsule_taper(xx,yy,a,b,hr*.20,hr*.12),skin)
                f.put(_cov_capsule_taper(xx,yy,(wr[0]+ux*hr*.25+px*hr*.58,wr[1]+uy*hr*.25+py*hr*.58),(wr[0]+ux*hr*.68+px*hr*.78,wr[1]+uy*hr*.68+py*hr*.78),hr*.20,hr*.12),skin)
    for s in ('l','r'):
        if hold_hands.get(s): _draw_hold_front(f,g,hold_hands[s])
    # ---- neck and head, hair grouped in masses ----
    h=P['head']; hr=R['head']
    f.put(_cov_capsule_taper(xx,yy,(h[0],h[1]+hr*.55),neck,R['neck']*1.05,R['neck']*.92),skin)
    f.put(_ell(xx,yy,(h[0],h[1]+hr*.04),hr*.80,hr*.98),skin)
    if back:
        # hair base + deliberate lumps/locks + lower sweep
        f.put(_ell(xx,yy,(h[0],h[1]-hr*.08),hr*1.00,hr*1.02),hair)
        f.put(_ell(xx,yy,(h[0],h[1]+hr*.53),hr*.86,hr*.48),hair)
        f.put(_ell(xx,yy,(h[0]-hr*.80,h[1]+hr*.28),hr*.26,hr*.58,-.18),hair)
        f.put(_ell(xx,yy,(h[0]+hr*.80,h[1]+hr*.28),hr*.26,hr*.58,.18),hair)
        f.put(_ell(xx,yy,(h[0]+hr*.25,h[1]+hr*.70),hr*.34,hr*.25,.2),hair_sh,.65)
    else:
        # profile/frontal fallback: hair cap behind face
        f.put(_ell(xx,yy,(h[0],h[1]-hr*.38),hr*.94,hr*.70),hair)
        f.put(_ell(xx,yy,(h[0]-hr*.60,h[1]+hr*.0),hr*.22,hr*.48),hair)
        dirx=1 if facing=='right' else -1
        f.put(_ell(xx,yy,(h[0]+dirx*hr*.48,h[1]+hr*.12),hr*.105,hr*.065,0),hair)
        f.put(_cov_capsule_taper(xx,yy,(h[0]+dirx*hr*.62,h[1]+hr*.18),(h[0]+dirx*hr*.80,h[1]+hr*.28),hr*.08,hr*.06),skin_sh)
    # hair style variants (generic optional): long hair is a separate flowing mass
    hair_style=str(spec.get('paintHair','')).lower()
    long_hair = back and hair_style in ('long','long_hair','flow','flowing')
    hair_m=np.maximum(
        _ell(xx,yy,(h[0],h[1]-hr*.08),hr*1.0,hr*1.02),
        _ell(xx,yy,(h[0],h[1]+hr*.53),hr*.86,hr*.48) if back else _ell(xx,yy,(h[0],h[1]-hr*.38),hr*.94,hr*.70))
    if long_hair:
        sway=float(spec.get('hairSway',0.0) or 0.0)*hr
        mass_l=np.maximum(_cov_capsule_taper(xx,yy,(h[0]-hr*.62,h[1]+hr*.38),(h[0]-hr*.80+sway*.45,h[1]+hr*2.03),hr*.44,hr*.20),
                           _ell(xx,yy,(h[0]-hr*.72+sway*.2,h[1]+hr*1.20),hr*.37,hr*.76,-.18))
        mass_c=np.maximum(_cov_capsule_taper(xx,yy,(h[0],h[1]+hr*.62),(h[0]+sway,h[1]+hr*2.28),hr*.70,hr*.40),
                           _ell(xx,yy,(h[0]+sway*.35,h[1]+hr*1.55),hr*.54,hr*.88,.04))
        mass_r=np.maximum(_cov_capsule_taper(xx,yy,(h[0]+hr*.58,h[1]+hr*.43),(h[0]+hr*.73+sway*.55,h[1]+hr*1.95),hr*.37,hr*.16),
                           _ell(xx,yy,(h[0]+hr*.82+sway*.25,h[1]+hr*1.15),hr*.34,hr*.66,.16))
        long_m=np.maximum.reduce([mass_l,mass_c,mass_r]); f.put(long_m,hair); hair_m=np.maximum(hair_m,long_m)
        # dark locks make the flowing mass read as grouped hair, not a flat curtain
        for j in range(5):
            xx0=h[0]+(-.62+.30*j)*hr; pts=[(xx0,h[1]+hr*.52),(xx0+sway*.35+hr*.04,h[1]+hr*1.35),(xx0+sway*.84+hr*.10,h[1]+hr*(1.7+.12*(j%2)))]
            f.put(_mask_stroke(W,H,pts,hr*.09)*long_m,hair_sh,.34)
    if back:
        if spec.get('learnedBrush') is True:
            for i,ang in enumerate(_stroke_angles(8,rng)):
                sx=h[0]+hr*(-.70+.20*i); sy=h[1]-hr*.78+hr*.12*(i%3); ln=hr*(.52+.42*rng.random())
                pts=[(sx,sy),(sx+math.cos(ang)*ln*.52,sy+math.sin(ang)*ln*.52),(sx+math.cos(ang)*ln,sy+math.sin(ang)*ln)]
                f.put(_mask_stroke(W,H,pts,hr*.075)*hair_m,hair_hi,.25)
        else:
            for i in range(8):
                sx=h[0]+hr*(-.72+.20*i); sy=h[1]-hr*.80+hr*.16*(i%3)
                pts=[(sx,sy),(sx-.10*hr,sy+hr*.55),(sx+.18*hr,sy+hr*(.95 if i%2 else .76))]
                f.put(_mask_stroke(W,H,pts,hr*.075)*hair_m,hair_hi,.24)
        for i in range(4):
            sx=h[0]+hr*(-.58+.32*i)
            f.put(_mask_stroke(W,H,[(sx,h[1]+hr*.0),(sx+hr*.10,h[1]+hr*.48),(sx+hr*.36,h[1]+hr*.83)],hr*.10)*hair_m,hair_sh,.32)
    # ---- collar and folds on shirt (clipped to actual garment mask) ----
    if 'shoulder_l' in P and 'shoulder_r' in P:
        # a collar is the nape curve between shoulders, slightly lighter cloth,
        # clipped to shirt mask so it can never become a floating bar.
        cpts=[(neck[0]-R['neck']*1.38,neck[1]+R['neck']*.20), (neck[0]-R['neck']*.72,neck[1]+R['neck']*.74), (neck[0],neck[1]+R['neck']*.95), (neck[0]+R['neck']*.72,neck[1]+R['neck']*.74), (neck[0]+R['neck']*1.38,neck[1]+R['neck']*.20)]
        f.put(_mask_stroke(W,H,cpts,R['neck']*.66)*shirt_m,shirt_hi,.54)
    for i in range(4):
        # folds diverge from inner shoulder blades and armpits to waist
        s='l' if i<3 else 'r'; sh=P.get('shoulder_'+s,chest)
        sx=chest[0]+(.12 if i<3 else -.12)*R['chest']+(i%3-1)*R['chest']*.30
        sy=sh[1]+R['shoulder']*.76
        pts=[(sx,sy),(sx+.12*R['chest']*(1 if i<3 else -1),waist[1]-R['chest']*.23),(sx+.36*R['chest']*(1 if i<3 else -1),waist[1])]
        f.put(_mask_stroke(W,H,pts,R['chest']*.085)*shirt_m,shirt_sh,.15)
    # restrained small brush marks on trousers/arm (local, not a global overlay)
    for s in ('l','r'):
        hip=P.get('hip_'+s); knee=P.get('knee_'+s); ankle=P.get('ankle_'+s)
        if hip and knee:
            pts=[(hip[0]+R['thigh']*.28,hip[1]+R['thigh']*.20),(hip[0]+R['thigh']*.18,knee[1]-R['thigh']*.26),(hip[0]+R['thigh']*.05,knee[1]-R['thigh']*.05)]
            f.put(_mask_stroke(W,H,pts,R['thigh']*.16)*_cov_capsule_taper(xx,yy,hip,knee,R['thigh']*1.02,R['thigh']*.78),pants_sh,.25)
    # ---- perimeter rim light: derive from actual finished silhouette, direction from paintRim ----
    rim=spec.get('paintRim') if isinstance(spec.get('paintRim'),dict) else {}
    if rim and rim.get('enabled') is True:
        try:
            cc=parse_color_rgba(rim.get('color','#ffd391'), getattr(ctx,'palette',{}) or {})[:3].astype(float); strength=float(rim.get('strength',.55)); d=rim.get('dir',[0,1])
            k=max(2.0,min(W,H)*.011); dx=k*float(d[0]); dy=k*float(d[1]); # edge toward light: subtract shifted inward shape
            band=np.clip(_shift2(f.acc,-dx,-dy)-f.acc*0,0,1)
            # rim where shape not covered by same shape shifted opposite light
            band=np.clip(f.acc - _shift2(f.acc,-dx,-dy),0,1)
            # also allow a soft halo fringe inside along bottom/other side? keep restrained
            band=np.clip(band*(.55+.45*f.acc),0,1)
            f.put(band,cc,strength)
        except Exception:
            pass
    # optional actual Blender guide: use its luminance to bias value facets (not copy pixels)
    if isinstance(guide,dict) and isinstance(guide.get('luma'),np.ndarray) and guide['luma'].shape==(H,W):
        gl=guide['luma']; ga=guide.get('alpha',np.ones_like(gl)); valid=gl[ga>.5]
        if valid.size:
            med=float(np.median(valid)); half=max(1e-4,float(np.std(valid)))
            # warm/cool facet overlay only where the body is, low opacity
            f.put(f.acc*((gl<med-half*.35)&(ga>.5)),shirt_sh,.12)
            f.put(f.acc*((gl>med+half*.5)&(ga>.5)),shirt_hi,.10)
    src,a=f.result(); return src,a,str(spec.get('blend','normal'))
