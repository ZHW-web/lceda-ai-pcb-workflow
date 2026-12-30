# EDA 严格连通审计：只认 几何相交 / 端点搭接（T型）/ 铜箔重叠 —— 对标 EDA ratlines
import json, math, sys
from collections import defaultdict

def pt_seg(px, py, x1, y1, x2, y2):
    dx = x2 - x1; dy = y2 - y1; L2 = dx * dx + dy * dy
    if L2 == 0: return math.hypot(px - x1, py - y1), (x1, y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)), (x1 + t * dx, y1 + t * dy)

def _ccw(ax, ay, bx, by, cx, cy):
    return (cy - ay) * (bx - ax) > (by - ay) * (cx - ax)

def segs_cross(a, b):
    (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2) = a, b
    if _ccw(ax1, ay1, bx1, by1, bx2, by2) != _ccw(ax2, ay2, bx1, by1, bx2, by2) and \
       _ccw(ax1, ay1, ax2, ay2, bx1, by1) != _ccw(ax1, ay1, ax2, ay2, bx2, by2):
        return True
    return False

def seg_end_on_seg(a, b):
    """a 的端点落在 b 上（含 b 的半宽容差）"""
    (ax1, ay1, ax2, ay2, wa), (bx1, by1, bx2, by2, wb) = a, b
    tol = wb / 2.0 + 0.5
    for px, py in ((ax1, ay1), (ax2, ay2)):
        d, _ = pt_seg(px, py, bx1, by1, bx2, by2)
        if d <= tol:
            return True
    return False

def seg_seg_connect(a, b):
    A4, B4 = a[:4], b[:4]
    if segs_cross(A4, B4): return True
    return seg_end_on_seg(a[:5], b[:5]) or seg_end_on_seg(b[:5], a[:5])

def audit_strict(segs, vias, pads, pour_nets=('GND',)):
    by_net_segs = defaultdict(list); by_net_vias = defaultdict(list)
    pads_by_net = defaultdict(list)
    for s in segs: by_net_segs[s['net']].append(s)
    for v in vias: by_net_vias[v['net']].append(v)
    for p in pads:
        if p.get('term', True) and not p.get('virt'):
            pads_by_net[p['net']].append(p)
    out = {}
    for net in set(list(by_net_segs) + list(by_net_vias) + list(pads_by_net)):
        if net in pour_nets: continue
        segs_n = by_net_segs.get(net, []); vias_n = by_net_vias.get(net, []); pp = pads_by_net.get(net, [])
        n = len(segs_n) + len(vias_n) + len(pp)
        if n == 0: continue
        par = list(range(n))
        def find(i):
            while par[i] != i:
                par[i] = par[par[i]]; i = par[i]
            return i
        def uni(i, j):
            a, b = find(i), find(j)
            if a != b: par[a] = b
        S = [(s['x1'], s['y1'], s['x2'], s['y2'], s['w'], s['layer']) for s in segs_n]
        for i in range(len(segs_n)):
            for j in range(i + 1, len(segs_n)):
                if S[i][5] != S[j][5]: continue
                if seg_seg_connect(S[i], S[j]): uni(i, j)
        for vi, v in enumerate(vias_n):
            for i in range(len(segs_n)):
                d, _ = pt_seg(v['x'], v['y'], *S[i][:4])
                if d <= S[i][4] / 2 + 11.8 + 0.5: uni(len(segs_n) + vi, i)
            for vj in range(vi):
                if math.hypot(v['x'] - vias_n[vj]['x'], v['y'] - vias_n[vj]['y']) <= 23.6 + 0.5:
                    uni(len(segs_n) + vi, len(segs_n) + vj)
        for pi, p in enumerate(pp):
            base = len(segs_n) + len(vias_n) + pi
            pr = max(p['si']['w'], p['si']['h']) / 2.0
            for i in range(len(segs_n)):
                if S[i][5] == 0 or p['layer'] == 12:
                    d, _ = pt_seg(p['x'], p['y'], *S[i][:4])
                    if d <= pr + S[i][4] / 2 + 0.5: uni(base, i)
            for vi, v in enumerate(vias_n):
                if p['layer'] == 12 or math.hypot(p['x'] - v['x'], p['y'] - v['y']) <= pr + 11.8 + 0.5:
                    if p['layer'] == 12 or True:
                        uni(base, len(segs_n) + vi)
        groups = defaultdict(list)
        for i in range(n):
            groups[find(i)].append(i)
        if len(groups) > 1:
            out[net] = len(groups)
    return out

if __name__ == '__main__':
    from router import load
    src = sys.argv[1] if len(sys.argv) > 1 else 'eda_copper.json'
    d = json.load(open(src))
    pads = load()
    res = audit_strict(d['segs'], d['vias'], pads)
    total = sum(v - 1 for v in res.values())
    print('split nets:', len(res), 'breaks~', total)
    for k in sorted(res, key=lambda x: -res[x]):
        print('  %-8s %d groups' % (k, res[k]))
