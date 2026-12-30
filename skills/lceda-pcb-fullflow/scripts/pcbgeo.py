# -*- coding: utf-8 -*-
# PCB 几何模型 + 自研 A* 布线器（4 层板：Top=1 / Inner1=15(GND) / Inner2=16(+5V) / Bottom=2）
import json, math, heapq, sys, time, pickle
import numpy as np

GRID = 5.0
BW = 3937.0
NX = int(BW // GRID) + 1  # 788  -> cells 0..787, x = i*5
NY = NX
NN = NX * NY
VIA_R = 11.8   # 0.6mm via outer radius
VIA_DRILL = 11.8
CLEAR = 6.4    # 设计间距余量 (规则 0.152mm=5.98mil, 取 6.4)
SAFE = 0.0     # 栅格离散余量
EDGE = 12.0    # 板边铜距 0.3mm = 11.8mil

def r4(v):
    return round(v, 3)

# ---------------- shapes ----------------
def parse_poly_dims(sh):
    pts = sh[1]
    xs, ys = [], []
    pend = None
    for tok in pts:
        if isinstance(tok, (int, float)):
            if pend is None:
                pend = tok
            else:
                xs.append(pend); ys.append(tok); pend = None
        else:
            pend = None
    w = max(xs) - min(xs); h = max(ys) - min(ys)
    cx = (max(xs) + min(xs)) / 2.0; cy = (max(ys) + min(ys)) / 2.0
    return w, h, cx, cy

def shape_info(p):
    sh = p['pad']; kind = sh[0]
    cx, cy = p['x'], p['y']
    rot = math.radians(p.get('rot') or 0)
    if kind == 'RECT':
        w, h = sh[1], sh[2]
    elif kind in ('OVAL', 'ELLIPSE'):
        w, h = sh[1], sh[2]
    elif kind == 'POLYGON':
        w, h, pcx, pcy = parse_poly_dims(sh)
        cx, cy = pcx, pcy
        kind = 'RECT'
    elif kind == 'CIRCLE':
        w = h = sh[1] * 2 if len(sh) > 1 else 40
        kind = 'ELLIPSE'
    else:
        w, h = 40, 40
        kind = 'RECT'
    return dict(kind=kind, cx=cx, cy=cy, rot=rot, w=w, h=h)

def stamp(mask, si, infl):
    kind = si['kind']; cx = si['cx']; cy = si['cy']; rot = si['rot']; w = si['w']; h = si['h']
    R = 0.5 * math.hypot(w, h) + abs(infl) + 1
    i0 = max(0, int(math.floor((cx - R) / GRID))); i1 = min(NX - 1, int(math.ceil((cx + R) / GRID)))
    j0 = max(0, int(math.floor((cy - R) / GRID))); j1 = min(NY - 1, int(math.ceil((cy + R) / GRID)))
    if i1 < i0 or j1 < j0: return
    xs = np.arange(i0, i1 + 1) * GRID
    ys = np.arange(j0, j1 + 1) * GRID
    DX = xs[None, :] - cx
    DY = ys[:, None] - cy
    c = math.cos(rot); s = math.sin(rot)
    U = DX * c + DY * s
    V = -DX * s + DY * c
    if kind == 'RECT':
        occ = (np.abs(U) <= w / 2 + infl) & (np.abs(V) <= h / 2 + infl)
    elif kind == 'OVAL':
        r = min(w, h) / 2.0
        a = max(w / 2 - r, 0.0); b = max(h / 2 - r, 0.0)
        du = np.maximum(np.abs(U) - a, 0.0); dv = np.maximum(np.abs(V) - b, 0.0)
        occ = (du * du + dv * dv) <= (r + infl) ** 2
    elif kind == 'ELLIPSE':
        rx = w / 2 + infl; ry = h / 2 + infl
        occ = (U / rx) ** 2 + (V / ry) ** 2 <= 1.0
    else:
        occ = (np.abs(U) <= w / 2 + infl) & (np.abs(V) <= h / 2 + infl)
    sub = mask[j0:j1 + 1, i0:i1 + 1]
    np.logical_or(sub, occ, out=sub)

def stamp_seg(mask, x1, y1, x2, y2, rad):
    R = rad + 1
    i0 = max(0, int(math.floor((min(x1, x2) - R) / GRID))); i1 = min(NX - 1, int(math.ceil((max(x1, x2) + R) / GRID)))
    j0 = max(0, int(math.floor((min(y1, y2) - R) / GRID))); j1 = min(NY - 1, int(math.ceil((max(y1, y2) + R) / GRID)))
    if i1 < i0 or j1 < j0: return
    xs = np.arange(i0, i1 + 1) * GRID
    ys = np.arange(j0, j1 + 1) * GRID
    DX = xs[None, :] - x1
    DY = ys[:, None] - y1
    ex = x2 - x1; ey = y2 - y1
    L2 = ex * ex + ey * ey
    if L2 <= 1e-9:
        d2 = DX * DX + DY * DY
    else:
        t = np.clip((DX * ex + DY * ey) / L2, 0.0, 1.0)
        qx = DX - t * ex; qy = DY - t * ey
        d2 = qx * qx + qy * qy
    occ = d2 <= rad * rad
    sub = mask[j0:j1 + 1, i0:i1 + 1]
    np.logical_or(sub, occ, out=sub)

def cells_in_shape(si, shrink=0.0, mask_out=True):
    """返回焊盘形状内(收缩 shrink mil)所有格子中心 (j,i) 列表"""
    m = np.zeros((NY, NX), bool)
    stamp(m, si, -shrink)
    js, is_ = np.nonzero(m)
    return list(zip(js.tolist(), is_.tolist()))

def pad_short(si):
    return min(si['w'], si['h'])
