"""Pixel-only feature extractor for the Round7 small ranker (no source labels)."""
from __future__ import annotations
import math
import numpy as np
from PIL import Image, ImageFilter
import json

def blur(a,r):
    return np.asarray(Image.fromarray(np.uint8(np.clip(a,0,1)*255+.5)).filter(ImageFilter.GaussianBlur(r)),dtype=np.float64)/255

def feat(a):
    # a: uint8 RGB
    # EVERY feature is measured after a fixed 160x100 normalization; raw image
    # dimensions and source names never enter the feature vector (no resolution leak).
    small=np.asarray(Image.fromarray(np.asarray(a,dtype=np.uint8)).resize((160,100),Image.Resampling.BILINEAR),dtype=np.float64)/255
    rgb=small
    lum=rgb[...,0]*.2126+rgb[...,1]*.7152+rgb[...,2]*.0722
    sat=rgb.max(2)-rgb.min(2)
    # low-res pre-render pixels (16x10 luminance)
    tiny=np.asarray(Image.fromarray(np.uint8(np.clip(rgb,0,1)*255+.5)).resize((16,10),Image.Resampling.BOX),dtype=np.float64)/255
    tlug=tiny[...,0]*.2126+tiny[...,1]*.7152+tiny[...,2]*.0722
    # gradients / noise
    gx=np.zeros_like(lum); gy=np.zeros_like(lum); gx[:,1:-1]=(lum[:,2:]-lum[:,:-2])*.5; gy[1:-1]=(lum[2:]-lum[:-2])*.5
    mag=np.hypot(gx,gy); edge_density=float((mag>.08).mean()); edge95=float(np.quantile(mag,.95))
    noise=float(np.median(np.abs(lum-blur(lum,1.2))))
    hf_ratio=noise/(float(lum.std())+1e-4)
    # color
    hist=np.histogram(lum,bins=24,range=(0,1))[0].astype(float); p=hist/hist.sum(); entropy=float(-(p[p>0]*np.log(p[p>0])).sum())
    chroma=np.sqrt((rgb[...,0]-rgb[...,2])**2 + (rgb[...,0]-rgb[...,1])**2 + (rgb[...,1]-rgb[...,2])**2)/np.sqrt(3)
    hbins=np.histogram((np.arctan2(rgb[...,1]-rgb[...,2],rgb[...,0]-rgb[...,1])*180/math.pi)%360,bins=8,range=(0,360),weights=sat)[0]
    hbins=hbins/(hbins.sum()+1e-6)
    # foreground/geometry heuristic (border median color difference)
    border=np.concatenate([rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]],0)
    bg=np.median(border,axis=0)
    dev=np.sqrt(((rgb-bg)**2).sum(2))
    fg=dev>.16
    fg_ratio=float(fg.mean())
    # coarse components for visibility fragmentation
    gm=np.asarray(Image.fromarray(np.uint8(fg)*255).resize((40,25),Image.Resampling.BOX))>127
    seen=np.zeros_like(gm); comps=[]
    for y in range(gm.shape[0]):
      for x in range(gm.shape[1]):
        if gm[y,x] and not seen[y,x]:
          st=[(y,x)]; seen[y,x]=True; cnt=0
          while st:
            yy,xx=st.pop(); cnt+=1
            for dy,dx in ((1,0),(-1,0),(0,1),(0,-1)):
              ny,nx=yy+dy,xx+dx
              if 0<=ny<gm.shape[0] and 0<=nx<gm.shape[1] and gm[ny,nx] and not seen[ny,nx]: seen[ny,nx]=True; st.append((ny,nx))
          comps.append(cnt)
    total=max(1,sum(comps)); largest=max(comps) if comps else 0
    ys,xs=np.where(fg)
    if len(xs):
      x0,x1,y0,y1=xs.min(),xs.max()+1,ys.min(),ys.max()+1
      bbox=[x0/160,y0/100,x1/160,y1/100]; bbox_area=(x1-x0)*(y1-y0)/16000
      bx=(x0+x1)/2/160; by=(y0+y1)/2/100
      border_touch=(x0<=1 or y0<=1 or x1>=159 or y1>=99)
      margins=[x0/160,(160-x1)/160,y0/100,(100-y1)/100]
    else: bbox=[0,0,0,0]; bbox_area=0; bx=by=0; border_touch=False; margins=[0,0,0,0]
    # center activity: luminance variance/gradient vs border band
    gm2=mag; center=gm2[25:75,40:120].mean(); border_m=gm2[[0,1,2,-1,-2,-3]].mean(); center_ratio=float((center+1e-5)/(border_m+1e-5))
    # bounded/centre/dark-bright
    scal=[float(lum.mean()),float(lum.std()),float(np.quantile(lum,.98)-np.quantile(lum,.02)),float(sat.mean()),float(chroma.mean()),float((sat<.08).mean()),float((lum<.15).mean()),float((lum>.8).mean()),entropy,float(edge_density),float(edge95),noise,hf_ratio,fg_ratio,bbox_area,bx,by,*[float(m) for m in margins],float(border_touch),float(largest/max(1,total)),float(math.log1p(len(comps))),float(center_ratio)]
    # mean / std / quantiles by row of low-res luminance would add too much; use tiny grayscale only (160)
    return np.concatenate([np.array(scal,dtype=np.float64),hbins.astype(np.float64),tlug.reshape(-1)])


def load_model(path):
    with open(path,encoding='utf-8') as fh:
        m=json.loads(fh.read())
    return np.asarray(m['mean'],dtype=np.float64),np.asarray(m['std'],dtype=np.float64),np.asarray(m['w'],dtype=np.float64)

def image_features(arr):
    return feat(arr).astype(np.float64)

def image_score(arr, mean, std, w):
    return float(((feat(arr)-mean)/(std+1e-6))@w)
