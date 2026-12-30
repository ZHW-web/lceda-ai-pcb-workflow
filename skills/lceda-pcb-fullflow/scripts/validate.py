# -*- coding: utf-8 -*-
# 几何合规校验：不同网络间距、线宽、过孔间距（基于 route_result.json + 实际焊盘(含 PART_MOVES)）
import json, math, sys
from router import Router, load
from pcbgeo import CLEAR

pads = load()
res = json.load(open(sys.argv[1] if len(sys.argv) > 1 else 'route_result.json'))
segs = res['segs']; vias = res['vias']
# 只保留真实焊盘（虚拟端点不是铜）
rpads = [p for p in pads if not p.get('virt')]
for p in rpads:
    si = p['si']
    p['bb'] = (si['cx'] - si['w'] / 2, si['cy'] - si['h'] / 2, si['cx'] + si['w'] / 2, si['cy'] + si['h'] / 2)
for p in pads:
    if p.get('virt'):
        si = p['si']; p['bb'] = (si['cx'], si['cy'], si['cx'], si['cy'])

def dist_pt_pad(x, y, p):
    return _dpad(x, y, p['si'])

def _dpad(x, y, si):
    c = math.cos(si['rot']); s = math.sin(si['rot'])
    u = (x - si['cx']) * c + (y - si['cy']) * s
    v = -(x - si['cx']) * s + (y - si['cy']) * c
    w = si['w']; h = si['h']; kind = si['kind']
    if kind == 'ELLIPSE':
        if abs(w - h) < 1e-6:
            return math.hypot(u, v) - w / 2.0
        return max(abs(u) - w / 2.0, abs(v) - h / 2.0)
    if kind == 'OVAL':
        r = min(w, h) / 2.0
        a = max(w / 2 - r, 0.0); b = max(h / 2 - r, 0.0)
        du = max(abs(u) - a, 0.0); dv = max(abs(v) - b, 0.0)
        return math.hypot(du, dv) - r
    du = max(abs(u) - w / 2.0, 0.0); dv = max(abs(v) - h / 2.0, 0.0)
    return math.hypot(du, dv)

def seg_pt_dist(x1, y1, x2, y2, px, py):
    ex = x2 - x1; ey = y2 - y1
    L2 = ex * ex + ey * ey
    if L2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * ex + (py - y1) * ey) / L2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - (x1 + t * ex), py - (y1 + t * ey))

def seg_seg_dist(p1, p2, p3, p4):
    x1, y1 = p1; x2, y2 = p2; x3, y3 = p3; x4, y4 = p4
    def ccw(ax, ay, bx, by, cx, cy):
        return (cy - ay) * (bx - ax) - (by - ay) * (cx - ax)
    d1 = ccw(x1, y1, x2, y2, x3, y3); d2 = ccw(x1, y1, x2, y2, x4, y4)
    d3 = ccw(x3, y3, x4, y4, x1, y1); d4 = ccw(x3, y3, x4, y4, x2, y2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 != 0 and d2 != 0 and d3 != 0 and d4 != 0:
        return 0.0
    return min(seg_pt_dist(x1, y1, x2, y2, x3, y3), seg_pt_dist(x1, y1, x2, y2, x4, y4),
               seg_pt_dist(x3, y3, x4, y4, x1, y1), seg_pt_dist(x3, y3, x4, y4, x2, y2))

# 1) width
badw = 0
for s in segs:
    if s['w'] < 5.0 - 1e-6:
        badw += 1
# 2) seg-seg
viol_ss = []
for i in range(len(segs)):
    a = segs[i]
    for j in range(i + 1, len(segs)):
        b = segs[j]
        if a['net'] == b['net'] or a['layer'] != b['layer']:
            continue
        # bbox reject
        if max(a['x1'], a['x2']) + 30 < min(b['x1'], b['x2']) or max(b['x1'], b['x2']) + 30 < min(a['x1'], a['x2']): continue
        if max(a['y1'], a['y2']) + 30 < min(b['y1'], b['y2']) or max(b['y1'], b['y2']) + 30 < min(a['y1'], a['y2']): continue
        d = seg_seg_dist((a['x1'], a['y1']), (a['x2'], a['y2']), (b['x1'], b['y1']), (b['x2'], b['y2']))
        gap = d - a['w'] / 2 - b['w'] / 2
        if gap < 5.9:
            viol_ss.append((round(gap, 2), a['net'], b['net'], (round(a['x1'], 1), round(a['y1'], 1), round(a['x2'], 1), round(a['y2'], 1)), (round(b['x1'], 1), round(b['y1'], 1), round(b['x2'], 1), round(b['y2'], 1))))
# 3) seg-pad
viol_sp = []
for a in segs:
    lay = a['layer']
    for p in rpads:
        if p['net'] == a['net']: continue
        if not (p['layer'] == 12 or (p['layer'] == 1 and lay == 0)):
            continue
        bb = p['bb']; m = 30
        if max(a['x1'], a['x2']) + m < bb[0] or min(a['x1'], a['x2']) - m > bb[2] or max(a['y1'], a['y2']) + m < bb[1] or min(a['y1'], a['y2']) - m > bb[3]:
            continue
        d = seg_pt_dist(a['x1'], a['y1'], a['x2'], a['y2'], p['si']['cx'], p['si']['cy'])
        if d > a['w'] / 2 + max(p['si']['w'], p['si']['h']) + 25: continue
        L = math.hypot(a['x2'] - a['x1'], a['y2'] - a['y1'])
        n = max(2, int(L))
        best = 1e9
        for k in range(n + 1):
            t = k / n
            x = a['x1'] + (a['x2'] - a['x1']) * t; y = a['y1'] + (a['y2'] - a['y1']) * t
            d2 = _dpad(x, y, p['si'])
            if d2 < best: best = d2
        gap = best - a['w'] / 2
        if gap < 5.9:
            viol_sp.append((round(gap, 2), a['net'], p['id'], p['net'], (round(a['x1'], 1), round(a['y1'], 1), round(a['x2'], 1), round(a['y2'], 1))))
# 4) via checks
viol_v = []
for v in vias:
    for p in rpads:
        if p['net'] == v['net']: continue
        bb = p['bb']; m = 25
        if v['x'] + m < bb[0] or v['x'] - m > bb[2] or v['y'] + m < bb[1] or v['y'] - m > bb[3]: continue
        d = _dpad(v['x'], v['y'], p['si']) - 11.8
        if d < 5.9:
            viol_v.append((round(d, 2), v['net'], 'pad ' + p['id'], p['net']))
    for a in segs:
        if a['net'] == v['net']: continue
        d = seg_pt_dist(a['x1'], a['y1'], a['x2'], a['y2'], v['x'], v['y']) - 11.8 - a['w'] / 2
        if d < 5.9:
            viol_v.append((round(d, 2), v['net'], 'seg ' + a['net'], (round(v['x'], 1), round(v['y'], 1))))
for i in range(len(vias)):
    for j in range(i + 1, len(vias)):
        if vias[i]['net'] == vias[j]['net']: continue
        d = math.hypot(vias[i]['x'] - vias[j]['x'], vias[i]['y'] - vias[j]['y']) - 23.6
        if d < 5.9:
            viol_v.append((round(d, 2), vias[i]['net'], vias[j]['net'], 'via-via'))
# 5) 越界
viol_b = []
for a in segs:
    for (x, y) in ((a['x1'], a['y1']), (a['x2'], a['y2'])):
        if x - a['w'] / 2 < 11.8 or y - a['w'] / 2 < 11.8 or x + a['w'] / 2 > 3937 - 11.8 or y + a['w'] / 2 > 3937 - 11.8:
            viol_b.append((a['net'], round(x, 1), round(y, 1)))
            break
for v in vias:
    if v['x'] - 11.8 < 11.8 or v['y'] - 11.8 < 11.8 or v['x'] + 11.8 > 3937 - 11.8 or v['y'] + 11.8 > 3937 - 11.8:
        viol_b.append(('via ' + v['net'], round(v['x'], 1), round(v['y'], 1)))
print('segs', len(segs), 'vias', len(vias), 'fails', len(res.get('fails', [])))
print('bad width', badw)
print('seg-seg', len(viol_ss)); [print('  ', x) for x in sorted(viol_ss)[:15]]
print('seg-pad', len(viol_sp)); [print('  ', x) for x in sorted(viol_sp)[:15]]
print('via', len(viol_v)); [print('  ', x) for x in sorted(viol_v)[:20]]
print('edge', len(viol_b)); [print('  ', x) for x in viol_b[:10]]
