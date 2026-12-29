"""Round8 content-driven landscape painter (GVL landscape.algo='theory-v2').

Separates: time+light, weather, landform, ground-cover material, water body,
aerial perspective and focus.  Seed only changes arrangement/detail, never
selects one of three canned ink layouts. No boat/bird is added unless the
prompt explicitly asks for it. Pure-monochrome requests are respected.
"""
from __future__ import annotations

from .lexicon import ZH
import math, re
import numpy as np
from PIL import Image, ImageFilter
from .noise import fbm, ridged_fbm
from .art_theory import mix_light, hsv_shift, perspective_scale, focus_blur, _smooth

def _has(text, words):
    neg = re.compile(ZH["landscape_theory"]["exclude"])
    for w in words:
        for m in re.finditer(re.escape(w), text):
            if not neg.search(text[max(0, m.start()-10):m.start()]): return True
    return False

def _has_en(text, words):
    t = str(text or '').lower()
    for w in words:
        if re.search(r'(?<![a-z])' + re.escape(w) + r'(?![a-z])', t): return True
    return False

def analyze(prompt):
    p = str(prompt or '')
    q = p.replace(ZH["landscape_theory"]["sea_of_clouds"], '')
    time = 'day'
    if _has(p, ZH["landscape_theory"]["dawn"]) or _has_en(p, ['dawn','sunrise','morning','daybreak','first light','sunup']): time = 'dawn'
    elif _has(p, ZH["landscape_theory"]["dusk"]) or _has_en(p, ['dusk','twilight','evening']): time = 'dusk'
    elif _has(p, ZH["landscape_theory"]["sunset"]) or _has_en(p, ['sunset','sundown','golden hour']): time = 'sunset'
    elif _has(p, ZH["landscape_theory"]["night"]) or _has_en(p, ['night','nightfall','midnight','moonlit','starlit','starry']): time = 'night'
    rain = _has(p, ZH["landscape_theory"]["rain"]) or _has_en(p, ['rain','rainy','raining','drizzle','shower'])
    snow = _has(p, ZH["landscape_theory"]["snow"]) or _has_en(p, ['snow','snowy','snowfall','snowing'])
    mist = _has(p, ZH["landscape_theory"]["mist"]) or _has_en(p, ['mist','misty','fog','foggy','haze','hazy'])
    overcast = _has(p, ZH["landscape_theory"]["overcast"]) or _has_en(p, ['overcast','cloudy'])
    mountain = _has(p, ZH["landscape_theory"]["mountain"]) or _has_en(p, ['mountain','mountains','peak','peaks','ridge','ridges','alpine'])
    cliff = _has(p, ZH["landscape_theory"]["cliff"]) or _has_en(p, ['cliff','cliffs'])
    gorge = _has(p, ZH["landscape_theory"]["gorge"]) or _has_en(p, ['gorge','canyon','valley'])
    hill = _has(p, ZH["landscape_theory"]["hill"]) or _has_en(p, ['hill','hills'])
    plain = _has(p, ZH["landscape_theory"]["plain"]) or _has_en(p, ['plain','plains','meadow','grassland','prairie','field','fields'])
    forest = _has(p, ZH["landscape_theory"]["forest"]) or _has_en(p, ['forest','wood','woods','tree','trees'])
    desert = _has(p, ZH["landscape_theory"]["desert"]) or _has_en(p, ['desert','dune','dunes'])
    lake = _has(q, ZH["landscape_theory"]["lake"]) or _has_en(p, ['lake','lakes','pond','ponds'])
    sea = _has(q, ZH["landscape_theory"]["sea"]) or _has_en(p, ['sea','ocean','coast','shore','beach','bay'])
    river = _has(p, ZH["landscape_theory"]["river"]) or _has_en(p, ['river','stream','creek','waterfall'])
    mono = _has(p, ZH["landscape_theory"]["mono"]) or _has_en(p, ['monochrome','grayscale','greyscale','black and white'])
    autumn = _has(p, ZH["landscape_theory"]["autumn"]) or _has_en(p, ['autumn','fall foliage'])
    spring = _has(p, ZH["landscape_theory"]["spring"]) or _has_en(p, ['spring','blossom','blossoms'])
    boat = _has(p, ZH["landscape_theory"]["boat"]) or _has_en(p, ['boat','boats','sailboat','canoe','sail'])
    deep_focus = _has(p, ZH["landscape_theory"]["deep_focus"]) or _has_en(p, ['deep depth of field','everything in focus'])
    shallow_focus = _has(p, ZH["landscape_theory"]["shallow_focus"]) or _has_en(p, ['shallow depth of field','blurred background'])
    wheat = _has(p, ZH["landscape_theory"]["wheat"]) or _has_en(p, ['wheat','wheat field','wheatfield','barley','grain field'])
    return dict(prompt=p, time=time, rain=rain, snow=snow, mist=mist, overcast=overcast,
                mountain=mountain, cliff=cliff, gorge=gorge, hill=hill, plain=plain,
                forest=forest, desert=desert, water=('lake' if lake else 'sea' if sea else 'river' if river else None),
                mono=mono, autumn=autumn, spring=spring, boat=boat, deep_focus=deep_focus, shallow_focus=shallow_focus,
                wheat=wheat)

# sky top -> horizon colours for five light regimes
_PAL = {
 'dawn':    ((0.12,0.20,0.36),(0.48,0.40,0.56),(0.95,0.66,0.52)),
 'day':     ((0.13,0.34,0.61),(0.43,0.66,0.85),(0.82,0.89,0.93)),
 'sunset':  ((0.15,0.20,0.42),(0.63,0.35,0.41),(1.00,0.58,0.27)),
 'dusk':    ((0.055,0.065,0.16),(0.24,0.20,0.36),(0.45,0.30,0.37)),
 'night':   ((0.008,0.015,0.045),(0.035,0.058,0.12),(0.10,0.14,0.22)),
}
_LIGHT = {'dawn': (1.0,0.82,0.62,0.24), 'day': (1.0,0.96,0.80,0.62), 'sunset': (1.0,0.62,0.34,0.16),
          'dusk': (0.74,0.72,0.88,0.10), 'night': (0.70,0.79,0.96,0.12)}

def _ramp(v, colors):
    # v in 0..1, colours top/mid/horizon at 0/.55/1
    c=np.array(colors,float); return np.stack([np.interp(v,[0,.55,1],c[:,k]) for k in range(3)],axis=-1)

def _top_ridge(ux, base, amp, seed, gorge=0.0):
    n=fbm(ux*2.6+1.7, .37, 4, 2.0, .5, int(seed)+11)-.5
    r=ridged_fbm(ux*5.3+3.1, 1.1, 3, 2.0, .55, int(seed)+29)-.5
    top=base-amp*(.85*n+.55*r)
    if gorge: top=top+gorge*np.exp(-((ux-.5)/.17)**2)
    return top

def _add_cloud_wisps(img, a, W, H, seed, lightcol):
    """Sunset/dawn sky: irregular tapered cloud wisps from a curved band
    envelope x anisotropic fbm — not repeated ellipses nor a sine grid."""
    if a['time'] not in ('dawn','sunset') or a['rain'] or a['overcast']: return img
    vv,uu=np.mgrid[0:H,0:W]; u=(uu+.5)/W; v=(vv+.5)/H
    rng=np.random.default_rng(seed+1301)
    for i in range(11):
        cx=float(rng.uniform(.06,.94)); cy=float(rng.uniform(.08,.40)); rx=float(rng.uniform(.06,.22)); ry=float(rng.uniform(.012,.036)); curv=float(rng.uniform(-.16,.16)); phase=float(rng.uniform(0,6))
        t=(u-cx)/max(rx,1e-4); env=np.clip(1-t*t,0,1)**.85
        centre=cy+curv*t*t+.012*np.sin(t*2.4+phase)
        wav=.62+.38*(fbm(u*5.3+cx*7,v*12.3+.3,3,2,.55,seed+41+i)+.15)
        half=ry*env*wav
        mm=((v>centre-half)&(v<centre+half)&(np.abs(t)<1)).astype(float)
        if mm.max()<=0: continue
        col=lightcol*.75+np.array([.33,.14,.18])*.25
        img=mix_light(img,col,np.clip(mm*(.10+.09*i%3),0,.34))
    return img

def _add_wheat_ears(img, a, W, H, seed, horizon):
    """Content-flagged wheat field: ears, kernels and awns drawn with local
    strokes over the existing ground (not a text/prompt special case)."""
    if not a.get('wheat'): return img
    from PIL import Image, ImageDraw
    im=Image.fromarray(np.uint8(np.clip(img,0,1)*255)); dr=ImageDraw.Draw(im,'RGBA')
    rng=np.random.default_rng(seed+1711)
    for i in range(max(40, int(W*.075))):
        bx=float(rng.uniform(.02,.98)*W); by=float(rng.uniform(horizon+.08,.99)*H); hh=float(rng.uniform(.07,.21)*H); lean=float(rng.uniform(-.03,.03)*W)
        c=tuple(int(z) for z in rng.choice([(196,146,61,235),(226,178,78,235),(147,104,43,225),(166,126,65,225)]))
        dr.line([(bx,by),(bx+lean*.25,by-hh*.55),(bx+lean*.75,by-hh*.88)],fill=c,width=max(1,int(H*.0035)))
        for j in range(5):
            t=.74+.065*j; cx=bx+lean*t; cy=by-hh*t
            for sd in (-1,1): dr.ellipse((cx+sd*W*.006-W*.003,cy-H*.005,cx+sd*W*.006+W*.003,cy+H*.005),fill=c)
        for j in range(3): dr.line([(bx+lean*.9,by-hh*.92),(bx+lean*.9+(j-1)*W*.008,by-hh*.99-abs(j-1)*H*.007)],fill=(213,183,105,220),width=1)
    return np.asarray(im,dtype=float)/255.0

def render_theory_landscape(spec, W, H, seed):
    ls=spec.get('landscape',{}) if isinstance(spec,dict) else {}; a=analyze(ls.get('prompt',''))
    rng=np.random.default_rng(int(seed)&0x7fffffff); yy,xx=np.mgrid[0:H,0:W]; u=(xx+.5)/W; v=(yy+.5)/H; ux=u[0]; ar=W/max(1,H)
    pal=_PAL[a['time']]; top,mid,hor=[np.array(c,float) for c in pal]
    # smooth sky ramp, then horizon haze
    img=_ramp(v,pal)
    if a['overcast']: img=.55*img+.45*np.mean(img,axis=2,keepdims=True)*np.array([.82,.90,.95])
    if a['mist'] or a['rain']:
        band=np.exp(-((v-(.96 if a['water'] else .60))/.22)**2)*(.22 if a['mist'] else .07)
        img=mix_light(img,np.array([.78,.83,.86]),band)
    lightcol0=np.array(_LIGHT[a['time']][:3])
    img=_add_cloud_wisps(img,a,W,H,seed,lightcol0)
    if a['time'] not in ('night','dusk'):
        # sun sits near horizon for low-angle times (warm face vs cool back)
        sx=.24 if a['time']=='dawn' else (.72 if a['time']=='sunset' else .5)
        sy=.46 if a['time'] in ('dawn','sunset') else .18
        rr=np.sqrt(((u-sx)*ar)**2+(v-sy)**2); glow=np.exp(-(rr/.15)**2)*(.38 if a['time'] in ('dawn','sunset') else .18)
        disc=(rr < (.018 if a['time'] in ('dawn','sunset') else .025)).astype(float)
        img=mix_light(img,np.array(_LIGHT[a['time']][:3]),np.clip(glow+disc*.85,0,1))
    elif a['time']=='night':
        rr=np.sqrt(((u-.70)*ar)**2+(v-.20)**2); img=mix_light(img,np.array([.82,.88,.96]),np.exp(-(rr/.025)**2)*.9)
    horizon=.44 if a['mountain'] else (.48 if a['plain'] else .46)
    if a['desert']: horizon=.47
    # Generic open-water composition: with no relief/landform cue, there is no
    # fake mountain band. (Only semantic flags, never a sentence match.)
    open_sea = a['water']=='sea' and not any(a.get(k) for k in ('mountain','hill','gorge','cliff','plain','forest','desert'))
    if open_sea: horizon=.50
    # --- terrain bands: content decides amplitude / count; seed only phase ---
    amp=.21 if a['mountain'] else (.15 if a['hill'] or a['gorge'] else (.065 if a['plain'] else .05))
    base1=horizon+.005; top1=_top_ridge(ux,base1,amp*.62,seed+101,gorge=.10 if a['gorge'] else 0)
    base2=horizon+.14; top2=_top_ridge(ux,base2,amp*.82,seed+211,gorge=.13 if a['gorge'] else 0)
    base3=min(.69,horizon+.24); top3=_top_ridge(ux,base3,amp*.96,seed+307,gorge=.17 if a['gorge'] else 0)
    if a['mountain']:
        # dominant asymmetric summit + shoulder; avoids three parallel horizontal bands
        pkx=.31+.30*((int(seed)//17)%2); top3=top3-.16*np.exp(-((ux-pkx)/.115)**2)-.075*np.exp(-((ux-(.72 if pkx<.5 else .25))/.20)**2)
        top2=top2-.06*np.exp(-((ux-(pkx+.10))/.20)**2)
    if open_sea:
        bands=[]   # open water: no mountain-shaped strip of any opacity on the horizon
    elif not (a['mountain'] or a['gorge']):
        # plains/forest/desert: one low horizon + one foreground ground layer (not three bands)
        bands=[(top1,.75,0.30),(top3,1.0,0.0)]
    else:
        bands=[(top1,.72,0.36),(top2,.88,0.20),(top3,1.0,0.0)]
    # light-from-side sign: dawn light sits left, sunset right; day is mildly top-left.
    light_x={'dawn':-.28,'day':-.12,'sunset':.28,'dusk':-.10,'night':.18}[a['time']]
    lightcol=np.array(_LIGHT[a['time']][:3]); ambcol=np.array([.45,.56,.72]) if a['time']!='night' else np.array([.20,.28,.45])
    for b,(tp,op,depthmix) in enumerate(bands):
        # 2-D height-like field (not a 1-D column ribbon): crest line + sculpted 2-D noise.
        f1=fbm(u*(2.4+.35*b)+.7, v*(3.1+.3*b)+1.9, 4, 2.0, .52, seed+41+b*17)
        f2=ridged_fbm(u*5.5+v*.8+1.0, v*4.6+.3, 3, 2.0, .55, seed+42+b*19)
        if a['desert']:
            h=(v-tp)+.055*np.sin((u*3.5+v*2.4+.25*(f1-.5))*2*math.pi)+.045*(f1-.5)
        elif a['plain'] and not a['mountain']:
            h=(v-tp)+.025*(f1-.5)+.012*(f2-.5)
        else:
            h=(v-tp)+.090*(f1-.5)+.050*(f2-.5)
        mask=_smooth(-.004,.004,h)
        # gradient of the 2-D field gives spatially varying ridges/gullies; both u,v matter.
        gy,gx=np.gradient(h)
        face=np.clip(0.5 + 3.0*gx*light_x + .9*gy,0,1)
        contrast=.22 if a['time'] in ('dawn','sunset') else (.14 if a['time'] in ('night','dusk') else .10)
        if a['plain'] and not a['mountain']: basecol=np.array([.37,.45,.29]) if not a['autumn'] else np.array([.55,.42,.23])
        elif a['desert']: basecol=np.array([.65,.50,.31])
        else: basecol=np.array([.28,.32,.33]) if b<2 else np.array([.20,.25,.25])
        if a['snow']: basecol=mix_light(basecol,np.array([.88,.91,.94]),.62-.18*b)
        if a['forest'] and b>=1: basecol=mix_light(basecol,np.array([.10,.22,.16]),.55)
        if a['autumn']: basecol=mix_light(basecol,np.array([.63,.36,.16]),.35)
        if a['spring'] and b>=1: basecol=mix_light(basecol,np.array([.30,.48,.22]),.35)
        # light side warm, back side cool/ambient: the key/ambient law
        lit=face[...,None]*lightcol[None,None,:]; shadow=(1-face)[...,None]*ambcol[None,None,:]
        col=basecol[None,None,:]*(.47+.54*face[...,None]) + lit*contrast*.38 + shadow*.06
        tex=fbm(u*6.4+1.2+b,v*7.1+3.3+b,4,2.0,.5,seed+55+b*13)
        col=col*(.82+.36*tex[...,None])  # break flat contours into rock/grass/sand texture
        if a['snow']:
            # v grows DOWN: cap thickness varies with 2-D noise, not an even white stripe.
            depth=(.026 if b<2 else .020)*(.45+1.1*fbm(u*3.2+2,v*4.7+1,4,2,.5,seed+39+b))
            patch=_smooth(.34,.63,fbm(u*10.2+2.7,v*11.1+5.2,4,2,.55,seed+64+b))
            sm=(_smooth(-.003,.003,(tp+depth)-v)*mask*(.66-.12*b)*patch)[...,None]
            col=mix_light(col,np.array([.90,.93,.96])+lightcol*.03,sm[...,0])
        if a['forest'] and b==2:
            tree=np.exp(-((v-tp)/.13)**2)*(.30+.35*fbm(u*23+1,7.5,3,2,.55,seed+78))
            col=mix_light(col,np.array([.07,.16,.12]),np.clip(tree*.62,0,.62))
        # atmospheric perspective: distant bands mix toward horizon sky; no uniform world tint
        col=mix_light(col,hor[None,None,:],.32*depthmix+(.16 if a['mist'] else 0)*depthmix)
        img=img*(1-mask[...,None])+col*mask[...,None]
        # rim: a thin lit crest only on sun-facing side (edge, not full outline)
        crest=np.exp(-(h/.007)**2)*mask*face
        img=mix_light(img,lightcol,np.clip(crest*(.15 if a['time'] not in ('night','dusk') else .05),0,.25))
    # perspective affect actual tree sizes + spacing: smaller/sparser near horizon,
    # larger/denser toward lower v; uses the same horizon as the terrain.
    if a['forest']:
        for i in range(24):
            x=float(rng.uniform(.04,.96)); vv=float(rng.uniform(.55,.97))
            sc=float(perspective_scale(np.array([vv]),horizon,.18,1.05)[0])
            hh=.028*sc+.008; ww=.010*sc+.003
            in_tree=(v >= vv-hh) & (v <= vv) & (np.abs(u-x) <= ww*(v-(vv-hh))/hh)
            in_tree=in_tree & (v > horizon+.02)
            col=np.array([.055,.13,.095]) if not a['autumn'] else np.array([.27,.15,.065])
            img=img*(1-in_tree[...,None]*.78)+col[None,None,:]*in_tree[...,None]*.78
    # water body only when prompt names one (content first; no seeded river default)
    wk=a['water']
    if wk:
        if wk=='river':
            start=horizon+.12  # river begins in the valley near-ground, never in the sky
            tt=np.clip((v-start)/(1-start),0,1); cu=.5+.10*np.sin(tt*5.4+seed*.0007)+.035*np.sin(tt*11.0+1.7)
            width=.004+.11*tt**1.6; wm=(np.abs(u-cu)<width)*(v>start)
        else:
            # open sea: water immediately at horizon. Other water stays below the land.
            if open_sea:
                shore=horizon+.004+.004*fbm(ux*3+2,1.5,3,2,.5,seed+77)
            else:
                shore=horizon+(.22 if wk=='lake' else .26)+.010*fbm(ux*4+1,2.2,3,2,.5,seed+77)+.008*np.sin(ux*4.5+seed*.0007)
            wm=(v>shore[None,:])
        wcol=mix_light(pal[0],np.array([.16,.36,.50]),.58) if a['time']!='night' else np.array([.05,.10,.16])
        # dark cool base, warm specular sheen for low sun
        wcol=wcol*(.72+.22*np.sin((v*180+u*6)*.7+seed%17)*.08) if False else wcol
        wc=np.broadcast_to(wcol,(H,W,3))[...,:3]*np.ones((H,W,3))
        ripple=(fbm(u*7.1+1,v*19.3+2,4,2,.5,seed+731)-.5)*.085
        wc=wc+ripple[...,None]*.095
        if a['time'] in ('dawn','sunset') and not a['rain']:
            wc=mix_light(wc,lightcol,np.clip(np.exp(-((u-.27 if a['time']=='dawn' else u-.72)/.18)**2)*.20,0,.25))
        img=img*(1-wm[...,None]*.92)+wc*wm[...,None]*.92
        # broken warm glints only on water: irregular lengths/gaps, no sine rows
        if wk=='sea' and a['time'] in ('dawn','sunset') and not a['rain']:
            sunx=.24 if a['time']=='dawn' else .72
            gl=np.zeros((H,W),float); rg=np.random.default_rng(seed+171)
            for gi in range(64):
                t=float(rg.uniform(0,1)); yy=int(horizon*H+t*(H-horizon*H-1)); frac=t
                xc=sunx*W+rg.uniform(-1,1)*W*(.015+.10*frac)+(yy-horizon*H)*.07
                ww=max(2.0,W*(.012+.10*frac)*rg.uniform(.22,1.15)); hh=max(1.0,H*(.0015+.004*frac)*rg.uniform(.5,1.3))
                x0=max(0,int(xc-ww)); x1=min(W,int(xc+ww)+1); y0=max(0,int(yy-hh)); y1=min(H,int(yy+hh)+1)
                if x1<=x0 or y1<=y0: continue
                tx=np.arange(x0,x1); prof=np.clip(1-((tx-xc)/max(1,ww))**2,0,1)**.9
                gl[y0:y1,x0:x1]=np.maximum(gl[y0:y1,x0:x1],prof[None,:]*rg.uniform(.28,.82))
            img=mix_light(img,lightcol,np.clip(gl*wm*.85,0,.8))
        # one small boat only on explicit request; never seeded
        if a['boat']:
            bx=.35+.3*((seed>>4)%100)/100 if wk=='lake' else .58; by=.82 if wk!='river' else .82
            boat=(np.abs(u-bx)<.045)*np.exp(-((v-by)/.013)**2)*wm*(v<.9)
            img=mix_light(img,np.array([.10,.14,.15]),np.clip(boat*.8,0,1))
    img=_add_wheat_ears(img,a,W,H,seed,horizon)
    # focus: keep a chosen mid/far peak crisp, soften unimportant extremes (spatial cue)
    focusx=.5
    focus_amt=0.0 if a['deep_focus'] else (.50 if a['shallow_focus'] else (.22 if a['mountain'] else .15))
    focus_in=.08 if a['shallow_focus'] else .28; focus_out=.65 if a['shallow_focus'] else .95
    img=focus_blur(img,amount=focus_amt,center=(focusx,.56),inner=focus_in,outer=focus_out,
                   radius=max(1.0,min(W,H)*(.018 if a['shallow_focus'] else .006)))
    # rain streaks are an independent weather layer, not a recolor
    if a['rain']:
        rr=np.zeros((H,W)); from PIL import ImageDraw
        for _ in range(int(55*W/960)):
            x=float(rng.uniform(0,W)); y0=float(rng.uniform(.05,.5)*H); ln=float(rng.uniform(.025,.08)*H)
            y1=min(H-1,int(y0+ln)); x1=max(0,int(x-.18*ln)); rr[int(y0):y1,x1:max(x1+1,int(x))]+=0.25
        rr=np.asarray(Image.fromarray(np.uint8(np.clip(rr,0,1)*255)).filter(ImageFilter.GaussianBlur(.5)),float)/255
        img=mix_light(img,np.array([.72,.79,.82]),np.clip(rr*.55,0,.5))
    if a['mono']:
        l=img[...,0]*.2126+img[...,1]*.7152+img[...,2]*.0722
        img=np.repeat(l[...,None],3,axis=2)*np.array([.98,.97,.94])
    return np.clip(img*255+.5,0,255).astype(np.uint8)
