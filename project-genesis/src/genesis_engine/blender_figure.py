"""Round11 local Blender 3D figure layer backend.
The fixed Blender script receives only validated numeric joint/radius/color data
and an enum facing value; it never receives GVL expressions or planner code.
Successful RGBA render is cached locally. Timeout/memory bounded. If Blender is
missing or fails, figure.render_figure_layer falls back to the original 2D
renderer and records the warning (no model/network involvement).
"""
from __future__ import annotations
import hashlib, json, math, os, shutil, subprocess, tempfile, time
from pathlib import Path
from PIL import Image
import numpy as np

BLENDER = os.environ.get('GENESIS_BLENDER_BIN', '/Applications/Blender.app/Contents/MacOS/Blender')
SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'blender_figure_render.py'
CACHE_VERSION = 'r12-blenderfigure-1'
CACHE_DIR = Path(__file__).resolve().parents[2] / 'data' / 'blender_figure_cache'
REQUIRED_JOINTS = ('head','neck','chest','pelvis','shoulder_l','shoulder_r','elbow_l','elbow_r','wrist_l','wrist_r','hip_l','hip_r','knee_l','knee_r','ankle_l','ankle_r')
RADII = ('head','neck','chest','pelvis','shoulder','hip','trapezius','upper_arm','forearm','thigh','shin','hand','foot','belt','part')


def _is_num(x): return isinstance(x, (int,float)) and math.isfinite(float(x))


def _payload(spec, geometry, width, height):
    if not isinstance(geometry, dict): raise ValueError('no figure geometry captured')
    j = geometry.get('joints') or {}; r = geometry.get('radii') or {}; c = geometry.get('colors') or {}
    if any(k not in j or not (isinstance(j[k], list) and len(j[k])==2 and all(_is_num(x) for x in j[k])) for k in REQUIRED_JOINTS):
        raise ValueError('invalid figure joints for Blender')
    if any(k not in r or not _is_num(r[k]) or not (-1e-9 <= float(r[k]) <= .5) for k in RADII):
        raise ValueError('invalid figure radii for Blender')
    cols = {}
    for k in ('skin','shirt','pants','hair','shoe','belt'):
        v = c.get(k);
        if not isinstance(v, dict) or not (isinstance(v.get('rgb'), list) and len(v['rgb'])==3 and all(_is_num(x) and 0 <= x <= 1 for x in v['rgb'])) or not _is_num(v.get('alpha')):
            raise ValueError('invalid figure color '+k)
        cols[k] = {'rgb':[float(x) for x in v['rgb']], 'alpha':float(v['alpha'])}
    facing = geometry.get('facing'); facing = facing if facing in ('left','right','back') else 'right'
    support = []
    if isinstance(spec.get('support'), list):
        for pt in spec['support'][:12]:
            if isinstance(pt, (list, tuple)) and len(pt) == 2 and all(_is_num(x) for x in pt): support.append([float(pt[0]), float(pt[1])])
    return {'version': CACHE_VERSION, 'width': int(width), 'height': int(height), 'facing': facing,
            'joints': {k:[float(j[k][0]),float(j[k][1])] for k in REQUIRED_JOINTS},
            'radii': {k:float(r[k]) for k in RADII}, 'colors': cols, 'support': support}


def render_blender_figure(spec, ctx, geometry, fallback):
    width, height = int(ctx.width), int(ctx.height)
    payload = _payload(spec, geometry, width, height)
    # invalidate cache whenever the fixed Blender script changes
    skey = hashlib.sha256((SCRIPT.read_text() if SCRIPT.exists() else '').encode()).hexdigest()[:16]
    key = hashlib.sha256((skey + json.dumps(payload, sort_keys=True, separators=(',',':'))).encode()).hexdigest()[:32]
    cache_dir = Path(os.environ.get('GENESIS_BLENDER_CACHE_DIR', CACHE_DIR))
    cache_dir.mkdir(parents=True, exist_ok=True)
    png = cache_dir / (key + '.png')
    cache_hit = bool(png.exists())
    if not cache_hit:
        if not Path(BLENDER).exists(): raise RuntimeError('Blender executable not found: '+BLENDER)
        if not SCRIPT.exists(): raise RuntimeError('fixed Blender figure script missing')
        timeout = float(os.environ.get('GENESIS_BLENDER_TIMEOUT', '120'))
        mem_mb = int(os.environ.get('GENESIS_BLENDER_MEM_MB', '5120'))
        def _limits():
            try:
                import resource
                lim = mem_mb * 1024 * 1024
                resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
                resource.setrlimit(resource.RLIMIT_CPU, (int(timeout)+5, int(timeout)+10))
            except Exception:
                pass
        with tempfile.TemporaryDirectory(prefix='genesis-blender-fig-') as td:
            ip = Path(td) / 'input.json'; op = Path(td) / 'out.png'
            ip.write_text(json.dumps(payload, ensure_ascii=False))
            cmd = [BLENDER, '--background', '--factory-startup', '--disable-autoexec', '--threads', '2',
                   '--python', str(SCRIPT), '--', str(ip), str(op)]
            started = time.time()
            try:
                p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   timeout=timeout, preexec_fn=_limits, start_new_session=True)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f'Blender figure timeout after {timeout:g}s')
            if p.returncode != 0 or not op.exists():
                tail = (p.stderr or p.stdout or '')[-600:].replace('\n',' ')
                raise RuntimeError(f'Blender figure failed rc={p.returncode}: {tail}')
            op.replace(png)
            meta = {'seconds': round(time.time()-started,3), 'width': width, 'height': height}
            (cache_dir / (key+'.json')).write_text(json.dumps(meta))
    im = Image.open(png).convert('RGBA')
    if im.size != (width, height): raise RuntimeError(f'Blender figure size {im.size} != {(width,height)}')
    arr = np.asarray(im, dtype=np.float64) / 255.0
    alpha = np.clip(arr[...,3],0,1) * float(spec.get('opacity',1.0))
    if not hasattr(ctx, 'blender_used'): ctx.blender_used = []
    ctx.blender_used.append({'figure_id': geometry.get('figure_id'), 'cache': cache_hit, 'cache_hit': cache_hit,
                              'cache_key': key, 'cache_version': CACHE_VERSION})
    return np.clip(arr[...,:3],0,1), alpha, str(spec.get('blend','normal'))
