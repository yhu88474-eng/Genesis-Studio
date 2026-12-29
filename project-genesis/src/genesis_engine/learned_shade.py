"""Round11 local learned shading residual model (numpy only, trained from scratch).
Inputs per pixel: material albedo + world normal + two light directions/colors/energies.
Output: RGB residual added to albedo. Produces pixels; not a scorer or prompt helper.
Weights are local .npz; no pretrained models, no network, no cloud model changes.
"""
from __future__ import annotations
import json, math
from pathlib import Path
import numpy as np


def srgb_to_linear(x):
    x = np.asarray(x, dtype=np.float32)
    return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4).astype(np.float32)


def linear_to_srgb(x):
    x = np.clip(np.asarray(x, dtype=np.float32), 0, 1)
    return np.where(x <= .0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - .055).astype(np.float32)


def make_features(albedo, normal, lights):
    """17-d pixel feature map: albedo (3), plus per light: ndl, ndl*lightcolor (3),
    albedo_c*ndl*lightcolor_c (3).  Normal enters through n.L; no position leak."""
    a = np.asarray(albedo, dtype=np.float32); shape=a.shape[:-1]; a2=a.reshape(-1,3)
    n=np.asarray(normal,dtype=np.float32).reshape(-1,3)
    n=n/np.maximum(np.sqrt((n*n).sum(-1,keepdims=True)),1e-6)
    parts=[a2]
    for l in lights:
        L=np.asarray(l['dir'],dtype=np.float32); L=L/max(np.linalg.norm(L),1e-6)
        ndl=np.clip(n@L,0,1)[:,None]
        col=(np.asarray(l['color'],dtype=np.float32)*float(l['energy'])).reshape(1,3)
        parts += [ndl, ndl*col]
        for c in range(3): parts.append(a2[:,c:c+1]*ndl*float(col[0,c]))
    return np.concatenate(parts,axis=-1).astype(np.float32).reshape(shape+(-1,))


def predict(albedo, normal, lights, weights):
    """Add the trained per-pixel shading/color residual to an unlit albedo."""
    f = make_features(albedo, normal, lights)
    r = f @ weights['W'] + weights.get('b', np.zeros(3, dtype=np.float32))
    return np.clip(np.asarray(albedo, dtype=np.float32) + r, 0, 1).astype(np.float32)

def load_model(path):
    z = np.load(path)
    return {k: z[k].astype(np.float32) for k in z.files}


def save_model(path, weights):
    np.savez_compressed(path, **{k: np.asarray(v, dtype=np.float32) for k, v in weights.items()})
