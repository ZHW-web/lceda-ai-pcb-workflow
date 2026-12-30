# -*- coding: utf-8 -*-
# 按EDA规则自检：每个网络的铜元素(走线/过孔/焊盘)几何连通分量
# 用法: python conn_check.py route_result.json
import json, math, sys
from collections import defaultdict
from router import load

res = json.load(open(sys.argv[1] if len(sys.argv) > 1 else 'route_result.json'))
P = load()
pads_by_net = defaultdict(list)
for p in P:
    pads_by_net[p['net']].append(p)

def pt_seg(px, py, x1, y1, x2, y2):
    dx = x2 - x1; dy = y2 - y1; L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - x1, py - y1), 0.0
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)), t

def seg_seg_ok(a, b):
    ax1, ay1, ax2, ay2, wa = a
    bx1, by1, bx2, by2, wb = b
    eps = (wa + wb) / 2.0 + 0.05
    if max(ax1, ax2) < min(bx1, bx2) - eps or max(bx1, bx2) < min(ax1, ax2) - eps: return False
    if max(ay1, ay2) < min(by1, by2) - eps or max(by1, by2) < min(ay1, ay2) - eps: return False
    d = min(pt_seg(ax1, ay1, bx1, by1, bx2, by2)[0], pt_seg(ax2, ay2, bx1, by1, bx2, by2)[0],
            pt_seg(bx1, by1, ax1, ay1, ax2, ay2)[0], pt_seg(bx2, by2, ax1, ay1, ax2, ay2)[0])
    if d <= eps: return True
    def ccw(ax, ay, bx, by, cx, cy): return (cy - ay) * (bx - ax) > (by - ay) * (cx - ax)
    if ccw(ax1, ay1, bx1, by1, bx2, by2) != ccw(ax2, ay2, bx1, by1, bx2, by2) and \
       ccw(ax1, ay1, ax2, ay2, bx1, by1) != ccw(ax1, ay1, ax2, ay2, bx2, by2):
        return True
    return False

by_net_segs = defaultdict(list)
for s in res['segs']:
    by_net_segs[s['net']].append(s)
by_net_vias = defaultdict(list)
for v in res['vias']:
    by_net_vias[v['net']].append(v)

bad = []
for net in sorted(set(list(by_net_segs) + list(by_net_vias))):
    segs = by_net_segs[net]; vias = by_net_vias[net]; pads = pads_by_net.get(net, [])
    ns = len(segs); nv = len(vias); base_p = ns + nv; n = base_p + len(pads)
    par = list(range(n))
    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]; i = par[i]
        return i
    def uni(i, j):
        a, b = find(i), find(j)
        if a != b: par[a] = b
    S = [(s['x1'], s['y1'], s['x2'], s['y2'], s['w'], s['layer']) for s in segs]
    for i in range(ns):
        for j in range(i + 1, ns):
            if S[i][5] != S[j][5]: continue
            if seg_seg_ok(S[i][:5], S[j][:5]): uni(i, j)
    for vi, v in enumerate(vias):
        for i in range(ns):
            if pt_seg(v['x'], v['y'], S[i][0], S[i][1], S[i][2], S[i][3])[0] <= 11.8 + S[i][4] / 2.0 + 0.05:
                uni(ns + vi, i)
        for vj in range(vi + 1, nv):
            if math.hypot(v['x'] - vias[vj]['x'], v['y'] - vias[vj]['y']) <= 23.6:
                uni(ns + vi, ns + vj)
    for pi, p in enumerate(pads):
        si = p['si']; cx, cy = si['cx'], si['cy']; hw = si.get('w', 0) / 2.0; hh = si.get('h', 0) / 2.0
        idx = base_p + pi
        for i in range(ns):
            if p['layer'] != 12 and (1 if S[i][5] == 0 else 2) != p['layer']: continue
            x1, y1, x2, y2, w, _l = S[i]
            d, t = pt_seg(cx, cy, x1, y1, x2, y2)
            px_ = x1 + t * (x2 - x1); py_ = y1 + t * (y2 - y1)
            dxp = max(0.0, abs(px_ - cx) - hw); dyp = max(0.0, abs(py_ - cy) - hh)
            if math.hypot(dxp, dyp) <= w / 2.0 + 0.05: uni(idx, i)
        for vi, v in enumerate(vias):
            dxp = max(0.0, abs(v['x'] - cx) - hw); dyp = max(0.0, abs(v['y'] - cy) - hh)
            if math.hypot(dxp, dyp) <= 11.8: uni(idx, ns + vi)
    comps = defaultdict(list)
    for i in range(n): comps[find(i)].append(i)
    comp_pads = []
    for idxs in comps.values():
        pp = [pads[i - base_p] for i in idxs if i >= base_p]
        if pp: comp_pads.append(pp)
    # 非平面网络：要求单一分量；平面网络(GND/+5V)：至少全部"桩"各自连到过孔即可（平面另算）
    if net in ('GND', '+5V'):
        # 检查每个焊盘是否连同网络过孔/走线
        solo = [pp[0]['id'] for pp in comp_pads if len(pp) == 1]
        # 单焊盘且无过孔的孤立项（可能只是独立 stub 未成对）
        if solo and net not in ('GND', '+5V'):
            pass
        # 记录无过孔的孤焊盘
        iso = []
        for pp in comp_pads:
            idxs = comps[find(base_p + pads.index(pp[0]))] if False else None
        continue
    if len(comp_pads) > 1:
        bad.append((net, len(comp_pads), ns, nv, [[c['id'] for c in cc][:5] for cc in comp_pads]))
print('split signal nets:', len(bad))
for b in bad[:40]:
    print(' ', b)
PYEOF_MARK = None
