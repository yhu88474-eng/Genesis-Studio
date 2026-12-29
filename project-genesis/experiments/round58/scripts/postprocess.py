"""R58 unified finishing pass: gentle bloom, teal/warm grade, vignette, grain. Same for main, ablations, held-out."""
import argparse, numpy as np
from PIL import Image, ImageFilter
def finish(inp,out,bloom=1.0,grade=1.0,seed=5802):
    im=Image.open(inp).convert('RGB'); W,H=im.size
    arr=np.asarray(im).astype(np.float32)/255.0
    # ---- highlight bloom (screen) ----
    lum=arr[...,0]*.2126+arr[...,1]*.7152+arr[...,2]*.0722
    mask=np.clip((lum-.60)/.36,0,1)**1.4
    bright=arr*mask[...,None]
    b1=np.asarray(Image.fromarray(np.clip(bright*255,0,255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(11))).astype(np.float32)/255.0
    b2=np.asarray(Image.fromarray(np.clip(bright*255,0,255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(28))).astype(np.float32)/255.0
    glow=np.clip(b1*.62+b2*.38,0,1)*bloom
    arr=1-(1-arr)*(1-glow*.42)
    # ---- filmic gentle contrast + lift ----
    arr=np.clip(arr,0,1)
    arr=np.clip((arr-.015)*1.035,0,1)**.965
    # ---- split-tone: cool shadows, warm highlights ----
    l=arr[...,0]*.2126+arr[...,1]*.7152+arr[...,2]*.0722
    sw=((1-l)**2)[...,None]*grade; hw=(l**2)[...,None]*grade
    arr=arr*np.stack([1-.030*sw[...,0]+.050*hw[...,0], 1+.008*sw[...,0]+.008*hw[...,0], 1+.065*sw[...,0]-.042*hw[...,0]],axis=-1)
    # saturation
    l=arr[...,0]*.2126+arr[...,1]*.7152+arr[...,2]*.0722
    arr=l[...,None]+(arr-l[...,None])*1.075
    # ---- warm practical haze upper-centre (very subtle) ----
    yy,xx=np.mgrid[0:H,0:W].astype(np.float32); nx=xx/W; ny=yy/H
    haze=np.exp(-(((xx-620)/330)**2+((yy-20)/190)**2))*.055
    arr=1-(1-arr)*(1-np.stack([haze*1.0,haze*.72,haze*.45],axis=-1))
    # ---- vignette + low foreground falloff ----
    r2=((nx-.5)*1.05)**2+((ny-.48)*1.0)**2
    vig=1-.30*np.clip(r2/0.55,0,1)**1.15
    fall=1-.08*np.clip((ny-.78)/.22,0,1)**1.4
    arr*= (vig*fall)[...,None]
    # ---- fine film grain ----
    rng=np.random.default_rng(seed)
    g=rng.normal(0,.0055,(H,W,1)).astype(np.float32)
    arr=np.clip(arr+g,0,1)
    outim=Image.fromarray((arr*255+.5).astype(np.uint8))
    outim.save(out,quality=96)
    return out
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--in',dest='inp',required=True); ap.add_argument('--out',required=True); ap.add_argument('--bloom',type=float,default=1.0); ap.add_argument('--grade',type=float,default=1.0); a=ap.parse_args()
    finish(a.inp,a.out,a.bloom,a.grade)
