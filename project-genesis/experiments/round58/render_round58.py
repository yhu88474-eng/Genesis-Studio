#!/usr/bin/env python3
"""R58 offline entry: parameters -> Blender 3D garage/car/hinged door + world-space IK figure -> unified finishing.
No manual joints, no prompt-specific rules. Requires local Blender 5.x; no network."""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
BLENDER_DEFAULT='/Applications/Blender.app/Contents/MacOS/Blender'
def main():
    ap=argparse.ArgumentParser(description='R58 green-sedan door-pull illustration renderer (offline, self-contained)')
    ap.add_argument('--out',default=str(HERE/'renders/final/r58_main.jpg'))
    ap.add_argument('--raw-out',default=None)
    ap.add_argument('--projection-out',default=None)
    ap.add_argument('--metrics-out',default=None)
    ap.add_argument('--stature',type=float,default=1.72); ap.add_argument('--stance',type=float,default=1.0)
    ap.add_argument('--door-angle',type=float,default=80.0); ap.add_argument('--side',type=int,default=-1)
    ap.add_argument('--color',default='green'); ap.add_argument('--camera',default='default')
    ap.add_argument('--handle-z',type=float,default=0.95)
    ap.add_argument('--samples',type=int,default=40); ap.add_argument('--width',type=int,default=1280); ap.add_argument('--height',type=int,default=720)
    ap.add_argument('--figure',type=int,default=1,choices=[0,1]); ap.add_argument('--no-post',action='store_true')
    ap.add_argument('--blender',default=BLENDER_DEFAULT)
    a=ap.parse_args()
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    stem=out.stem
    raw=Path(a.raw_out) if a.raw_out else HERE/'renders/raw'/f'{stem}_raw.png'
    proj=Path(a.projection_out) if a.projection_out else HERE/'report/projections'/f'{stem}.json'
    met=Path(a.metrics_out) if a.metrics_out else HERE/'report/metrics'/f'{stem}.json'
    for p in (raw,proj,met): p.parent.mkdir(parents=True,exist_ok=True)
    cmd=[a.blender,'-b','--factory-startup','-P',str(HERE/'scripts/build_scene.py'),'--',
         '--out',str(raw),'--projection',str(proj),'--samples',str(a.samples),'--width',str(a.width),'--height',str(a.height),
         '--stature',str(a.stature),'--stance',str(a.stance),'--door-angle',str(a.door_angle),'--side',str(a.side),
         '--color',a.color,'--camera',a.camera,'--handle-z',str(a.handle_z),'--figure',str(a.figure)]
    t0=time.time(); log=subprocess.run(cmd,capture_output=True,text=True)
    if log.returncode!=0 or not raw.exists():
        print(log.stdout[-4000:]); print(log.stderr[-4000:],file=sys.stderr); raise SystemExit(f'Blender render failed ({log.returncode})')
    blender_sec=round(time.time()-t0,2)
    sys.path.insert(0,str(HERE/'scripts'))
    if not a.no_post:
        from postprocess import finish
        finish(str(raw),str(out))
    else:
        out=raw
    p=json.loads(proj.read_text()); pose=p['pose']; m=pose['metrics']
    rec={'round':58,'variant':{'stature':a.stature,'stance':a.stance,'door_angle':a.door_angle,'side':a.side,'color':a.color,'camera':a.camera,'handle_z':a.handle_z,'figure':bool(a.figure)},
         'resolution':[a.width,a.height],'samples':a.samples,'blender_seconds':blender_sec,
         'paths':{'raw':str(raw),'final':str(out),'projection':str(proj)},
         'pose_metrics':m,'handle_world':p['handle_world'],'handle_px':p['handle_final_px'],'hinge':p['hinge'],
         'camera':{'location':p['camera']['location'],'lens':p['camera']['lens']}}
    met.write_text(json.dumps(rec,ensure_ascii=False,indent=2))
    print(f"R58 OK {out} | {a.width}x{a.height} {a.samples}spp {blender_sec}s | palm_err={m['palm_err_m']} ankles_z={m['ankle_l_z_err_m']}/{m['ankle_r_z_err_m']} com={m['com_support']} stance={m['stance_m']} gaze={m['gaze_down_deg']}° handle={[round(x,1) for x in p['handle_final_px'][:2]]}")
if __name__=='__main__': main()
