# -*- coding: utf-8 -*-
# 自研 PCB 布线器：A* 栅格布线（5 mil 栅格，双层走线 Top/Bottom + 通孔过孔）
import json, math, heapq, sys, time, pickle, os
import numpy as np
from pcbgeo import *

W_TABLE = {
    'VIN_12V': 30.0, '12V_PROT': 30.0, '12V_SW_IN': 30.0, '+12V_SW': 30.0, 'BUCK_SW': 30.0,
    'LDO_IN': 20.0, 'VBUS': 20.0,
    'MOTOR1_P': 30.0, 'MOTOR1_N': 30.0, 'MOTOR2_P': 30.0, 'MOTOR2_N': 30.0,
    '+3V3': 8.0, 'BUCK_BOOT': 10.0,
}
W_DEF = 6.0
PLANE_NETS = {'GND': 8.0, '+5V': 8.0}

# 为给 MCU(U3) 四周留出规范扇出/布线通道，对紧贴引脚的若干外围阻容做位置微调（mil，绝对坐标）
PART_MOVES = {
    'C22': (2570, 2140),
    'C23': (1950, 2040),
    'C24': (2410, 1990),
    'C25': (2570, 2620),
    'C26': (2095, 2825),
    'C27': (2210, 2825),
    'C28': (1790, 2720),
    'C29': (2360, 2825),
    'C30': (3320, 2900),
    'C31': (3490, 2820),
    'C34': (3520, 2280),
    'L1': (1730, 3060),
    'LED4': (1870, 2030),
    'R10': (2570, 2260),
    'R11': (1790, 2210),
    'R12': (2560, 2480),
    'R13': (1790, 2600),
    'R14': (1790, 2390),
    'R16': (2750, 2700),
    'R4': (1480, 2580),
    'D4': (1180, 3720),
}

def load(apply_moves=True):
    G = json.load(open('pcb_geom2.out'))['value']['list']
    pads = []
    cc = {c['ref']: (c['x'], c['y']) for c in G}
    for c in G:
        ref = c['ref']
        dx = dy = 0.0
        if apply_moves and ref in PART_MOVES:
            dx = PART_MOVES[ref][0] - c['x']; dy = PART_MOVES[ref][1] - c['y']
            cc[ref] = (c['x'] + dx, c['y'] + dy)
        for p in c['pads']:
            si = shape_info(p)
            si['cx'] += dx; si['cy'] += dy
            pads.append(dict(id='%s.%s' % (ref, p['n']), ref=ref, n=p['n'], x=si['cx'], y=si['cy'],
                             layer=p['layer'], net=(p['net'] or '__NC__'), si=si, cc=cc[ref]))
    return pads

# 方向按角度循环排列：0=E,1=SE,2=S,3=SW,4=W,5=NW,6=N,7=NE
MOVES = [(1, 0, 5.0), (1, 1, 7.0711), (0, 1, 5.0), (-1, 1, 7.0711), (-1, 0, 5.0), (-1, -1, 7.0711), (0, -1, 5.0), (1, -1, 7.0711)]
VIA_COST = 55.0
TURN_COST = (0.0, 3.0, 8.0)   # 45° / 90° 转弯附加代价（抑制阶梯锯齿）
NDIR = 9

class Router:
    def __init__(self, pads):
        self.pads = pads
        self.segs = []   # dict(net, layer, x1,y1,x2,y2, w)
        self.vias = []   # dict(net, x, y)
        self.edge_margin_cache = {}
        self.reserved = []

    def build_blocked(self, net, width, include_own=False):
        R = CLEAR + SAFE + width / 2.0
        b0 = np.zeros((NY, NX), bool)
        b1 = np.zeros((NY, NX), bool)
        for p in self.pads:
            if (not include_own) and p['net'] == net:
                continue
            if p['layer'] == 1:
                stamp(b0, p['si'], R)
            else:
                stamp(b0, p['si'], R)
                stamp(b1, p['si'], R)
        for sg in self.segs:
            if (not include_own) and sg['net'] == net:
                continue
            rad = R + sg['w'] / 2.0
            if sg['layer'] == 0:
                stamp_seg(b0, sg['x1'], sg['y1'], sg['x2'], sg['y2'], rad)
            else:
                stamp_seg(b1, sg['x1'], sg['y1'], sg['x2'], sg['y2'], rad)
        for rs in self.reserved:
            if rs['net'] == net:
                continue
            rad = R + rs['w'] / 2.0
            stamp_seg(b0 if rs['layer'] == 0 else b1, rs['x1'], rs['y1'], rs['x2'], rs['y2'], rad)
        for v in self.vias:
            if (not include_own) and v['net'] == net:
                continue
            si = dict(kind='ELLIPSE', cx=v['x'], cy=v['y'], rot=0.0, w=2 * VIA_R, h=2 * VIA_R)
            stamp(b0, si, R)
            stamp(b1, si, R)
        m = EDGE + width / 2.0 + SAFE
        i0 = int(math.ceil(m / GRID))
        i1 = int(math.floor((BW - m) / GRID))
        j0, j1 = i0, i1
        for b in (b0, b1):
            b[:, :i0] = True; b[:, i1 + 1:] = True
            b[:j0, :] = True; b[j1 + 1:, :] = True
        return b0, b1

    def build_via_blocked(self):
        R = CLEAR + SAFE + VIA_R
        b0 = np.zeros((NY, NX), bool)
        b1 = np.zeros((NY, NX), bool)
        for p in self.pads:
            stamp(b0, p['si'], R); stamp(b1, p['si'], R)
        for sg in self.segs:
            rad = R + sg['w'] / 2.0
            if sg['layer'] == 0:
                stamp_seg(b0, sg['x1'], sg['y1'], sg['x2'], sg['y2'], rad)
            else:
                stamp_seg(b1, sg['x1'], sg['y1'], sg['x2'], sg['y2'], rad)
        for rs in self.reserved:
            rad = R + rs['w'] / 2.0
            stamp_seg(b0 if rs['layer'] == 0 else b1, rs['x1'], rs['y1'], rs['x2'], rs['y2'], rad)
        for v in self.vias:
            si = dict(kind='ELLIPSE', cx=v['x'], cy=v['y'], rot=0.0, w=2 * VIA_R, h=2 * VIA_R)
            stamp(b0, si, R); stamp(b1, si, R)
        m = EDGE + VIA_R + SAFE
        i0 = int(math.ceil(m / GRID)); i1 = int(math.floor((BW - m) / GRID))
        for b in (b0, b1):
            b[:, :i0] = True; b[:, i1 + 1:] = True
            b[:i0, :] = True; b[i1 + 1:, :] = True
        return ~(b0 | b1)

    def astar(self, b0b, b1b, vb, starts, targets, hcenter, Rt, allow_via=True, max_expand=600000, deadline=None):
        """带方向状态 A*：state = node*9 + dir(0..7, 8=起点/过孔后)。返回 (path_nodes, expanded)"""
        tset = targets
        hcx, hcy = hcenter
        g = {}
        par = {}
        heap = []
        push = heapq.heappush; pop = heapq.heappop
        SQ2M1 = 0.41421356
        def octi(i, j):
            dx = abs(i * GRID - hcx); dy = abs(j * GRID - hcy)
            d = (dx if dx > dy else dy) + SQ2M1 * (dy if dx > dy else dx) - Rt
            return d if d > 0.0 else 0.0
        for s in starts:
            lay = s // NN; rem = s - lay * NN; j, i = divmod(rem, NX)
            hh = octi(i, j)
            st = s * 9 + 8
            g[st] = 0.0; par[st] = -1
            push(heap, (hh, hh, 0.0, st))
        exp = 0
        while heap:
            f, ph, gg, st = pop(heap)
            if gg > g.get(st, 1e18) + 1e-9:
                continue
            node, d = divmod(st, 9)
            if node in tset:
                path = []
                cur = st
                while cur != -1:
                    path.append(cur // 9); cur = par[cur]
                path.reverse()
                return path, exp
            exp += 1
            if exp > max_expand:
                return None, exp
            if deadline is not None and (exp & 8191) == 0 and time.time() > deadline:
                return None, -exp
            lay = node // NN
            rem = node - lay * NN
            j, i = divmod(rem, NX)
            b = b0b if lay == 0 else b1b
            base = node * 9
            for m in range(8):
                di, dj, cost = MOVES[m]
                if d != 8:
                    diff = (m - d) % 8
                    if diff > 4: diff = 8 - diff
                    if diff > 2:
                        continue
                    cost += TURN_COST[diff]
                ni = i + di; nj = j + dj
                if ni < 0 or ni >= NX or nj < 0 or nj >= NY:
                    continue
                k = nj * NX + ni
                if b[k]:
                    continue
                if di and dj:
                    if b[j * NX + ni] or b[nj * NX + i]:
                        continue
                ng = gg + cost
                nn = (lay * NN + k) * 9 + m
                old = g.get(nn)
                if old is None or ng < old - 1e-9:
                    g[nn] = ng; par[nn] = st
                    hh = octi(ni, nj)
                    push(heap, (ng + hh, hh, ng, nn))
            if allow_via:
                nb = b1b if lay == 0 else b0b
                k = j * NX + i
                if vb[k] and not nb[k]:
                    nn = ((1 - lay) * NN + k) * 9 + 8
                    ng = gg + VIA_COST
                    old = g.get(nn)
                    if old is None or ng < old - 1e-9:
                        g[nn] = ng; par[nn] = st
                        hh = octi(i, j)
                        push(heap, (ng + hh, hh, ng, nn))
        return None, exp

    def pad_cells(self, p, b0b=None, b1b=None, shrink=1.0):
        """返回 pad 内的起始/目标 node 列表（含层）"""
        cs = cells_in_shape(p['si'], shrink=shrink)
        layers = [0] if p['layer'] == 1 else [0, 1]
        out = []
        for lay in layers:
            b = b0b if lay == 0 else b1b
            for (j, i) in cs:
                k = j * NX + i
                if b is not None and b[k]:
                    continue
                out.append(lay * NN + k)
        return out

def node_xy(node):
    lay = node // NN
    j, i = divmod(node - lay * NN, NX)
    return lay, i, j

def zpoly(pts):
    """去除重复点与共线中点"""
    out = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < 1e-6 and abs(out[-1][1] - p[1]) < 1e-6:
            continue
        out.append((round(p[0], 3), round(p[1], 3)))
    if len(out) <= 2:
        return out
    res = [out[0]]
    for k in range(1, len(out) - 1):
        ax, ay = res[-1]; bx, by = out[k]; cx, cy = out[k + 1]
        d1x, d1y = bx - ax, by - ay; d2x, d2y = cx - bx, cy - by
        cross = d1x * d2y - d1y * d2x
        dot = d1x * d2x + d1y * d2y
        if abs(cross) < 1e-6 and dot > 0:
            continue
        res.append(out[k])
    res.append(out[-1])
    return res


def line_clear(a, bc, bl):
    i1, j1 = a; i2, j2 = bc
    di = i2 - i1; dj = j2 - j1
    if di == 0 and dj == 0:
        return True
    si = (di > 0) - (di < 0); sj = (dj > 0) - (dj < 0)
    if di != 0 and dj != 0 and abs(di) != abs(dj):
        return False
    n = max(abs(di), abs(dj))
    i, j = i1, j1
    for _ in range(n - 1):
        pi, pj = i, j
        i += si; j += sj
        if bl[j * NX + i]:
            return False
        if si and sj:
            if bl[pj * NX + i] or bl[j * NX + pi]:
                return False
    return True

def two_leg(a, e, bl):
    i1, j1 = a; i2, j2 = e
    di = i2 - i1; dj = j2 - j1
    si = (di > 0) - (di < 0); sj = (dj > 0) - (dj < 0)
    k = min(abs(di), abs(dj))
    cands = []
    if k > 0:
        cands.append((i1 + si * k, j1 + sj * k))                 # 斜线在前
        cands.append((i1 + si * (abs(di) - k), j1 + sj * (abs(dj) - k)))  # 直线在前
    for (ci, cj) in cands:
        if not bl[cj * NX + ci] and line_clear(a, (ci, cj), bl) and line_clear((ci, cj), e, bl):
            return (ci, cj)
    return None

def smooth_path(path, b0b, b1b):
    if not path or len(path) <= 2:
        return path
    runs = []
    cur = [path[0]]
    for n in path[1:]:
        if n // NN != cur[-1] // NN:
            runs.append(cur); cur = [n]
        else:
            cur.append(n)
    runs.append(cur)
    res = []
    for run in runs:
        lay = run[0] // NN
        bl = b0b if lay == 0 else b1b
        cells = [((n % NN) % NX, (n % NN) // NX) for n in run]
        m = len(cells)
        keep = [cells[0]]
        k = 0
        while k < m - 1:
            done = False
            for j in range(m - 1, k, -1):
                if line_clear(cells[k], cells[j], bl):
                    keep.append(cells[j]); k = j; done = True; break
            if done:
                continue
            # 尝试两段式（45°斜+直）
            for j in range(m - 1, k, -1):
                todo = two_leg(cells[k], cells[j], bl)
                if todo is not None:
                    # 需保证此拐点确实让路径更短/直：接受
                    keep.append(todo); keep.append(cells[j]); k = j; done = True; break
            if not done:
                keep.append(cells[k + 1]); k = k + 1
        # 去重保持拐角在路径上
        res.extend([lay * NN + j * NX + i for (i, j) in keep])
    return res

def path_to_geometry(path, sxy, txy):
    chains = []
    vias = []
    cur_lay = None
    cur_pts = []
    for node in path:
        lay, i, j = node_xy(node)
        x, y = i * GRID, j * GRID
        if cur_lay is None:
            cur_lay = lay; cur_pts = [(x, y)]
        elif lay == cur_lay:
            cur_pts.append((x, y))
        else:
            vias.append((x, y))
            chains.append(dict(layer=cur_lay, pts=cur_pts))
            cur_lay = lay; cur_pts = [(x, y)]
    chains.append(dict(layer=cur_lay, pts=cur_pts))
    chains[0]['pts'].insert(0, sxy)
    chains[-1]['pts'].append(txy)
    for ch in chains:
        ch['pts'] = zpoly(ch['pts'])
    chains = [c for c in chains if len(c['pts']) >= 2]
    return chains, vias


def endpoint_nodes(R, p, b0b, b1b, shrink=1.0):
    """终端候选格：虚拟端点用略放大的椭圆取格（避免被邻道间隙吃光），普通焊盘用原形状"""
    if p.get('virt'):
        si = dict(p['si']); si['w'] = si['w'] + 22.0; si['h'] = si['h'] + 22.0
        cs = cells_in_shape(si, shrink=0.0)
    else:
        cs = cells_in_shape(p['si'], shrink=shrink)
    layers = [0] if p['layer'] == 1 else [0, 1]
    out = []
    for lay in layers:
        b = b0b if lay == 0 else b1b
        for (j, i) in cs:
            k = j * NX + i
            if b is not None and b[k]:
                continue
            out.append(lay * NN + k)
    return out

def route_connection(R, net, pa, pb, width, max_expand=1200000, max_sec=15.0):
    b0, b1 = R.build_blocked(net, width)
    b0b, b1b = b0.tobytes(), b1.tobytes()
    viaok = R.build_via_blocked().tobytes()
    starts = endpoint_nodes(R, pa, b0b, b1b)
    if not starts:
        starts = endpoint_nodes(R, pa, None, None)
    targets = set(endpoint_nodes(R, pb, b0b, b1b))
    if not targets:
        targets = set(endpoint_nodes(R, pb, None, None))
    hc = (pb['x'], pb['y'])
    Rt = 0.5 * math.hypot(pb['si']['w'], pb['si']['h'])
    path, exp = R.astar(b0b, b1b, viaok, starts, targets, hc, Rt, max_expand=max_expand, deadline=time.time() + max_sec)
    if path is None:
        return None, exp
    path = smooth_path(path, b0b, b1b)
    chains, vias = path_to_geometry(path, (pa['x'], pa['y']), (pb['x'], pb['y']))
    return (chains, vias), exp

def commit_geometry(R, net, width, chains, vias, cid=None):
    for ch in chains:
        pts = ch['pts']
        for k in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[k], pts[k + 1]
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
                continue
            R.segs.append(dict(net=net, layer=ch['layer'], x1=x1, y1=y1, x2=x2, y2=y2, w=width, cid=cid))
    for (vx, vy) in vias:
        R.vias.append(dict(net=net, x=vx, y=vy, cid=cid))

def astar_stub(R, net, pad, width, radius=260.0, max_expand=80000):
    b0, b1 = R.build_blocked(net, width)
    b0b, b1b = b0.tobytes(), b1.tobytes()
    viaok_np = R.build_via_blocked()
    lay = 0 if pad['layer'] == 1 else 0
    vb = b0b if lay == 0 else b1b
    lo_i = max(0, int((pad['x'] - radius) / GRID)); hi_i = min(NX - 1, int((pad['x'] + radius) / GRID))
    lo_j = max(0, int((pad['y'] - radius) / GRID)); hi_j = min(NY - 1, int((pad['y'] + radius) / GRID))
    vok = viaok_np[lo_j:hi_j + 1, lo_i:hi_i + 1].tobytes()
    W = hi_i - lo_i + 1
    def vok_at(i, j):
        return vok[(j - lo_j) * W + (i - lo_i)]
    starts = [n - lay * NN for n in R.pad_cells(pad, b0b, b1b, shrink=1.0)] if lay == 0 else []
    if not starts:
        starts = [k for k in [jj * NX + ii for (jj, ii) in cells_in_shape(pad['si'], shrink=1.0)]]
    g = {}
    par = {}
    heap = []
    for s in starts:
        g[s] = 0.0; par[s] = -1
        heapq.heappush(heap, (0.0, 0.0, s))
    exp = 0
    while heap:
        f, gg, node = heapq.heappop(heap)
        if gg > g.get(node, 1e18) + 1e-9:
            continue
        j, i = divmod(node, NX)
        if gg >= 8.0 and i >= lo_i and i <= hi_i and j >= lo_j and j <= hi_j and vok_at(i, j) and not vb[node]:
            path = []
            cur = node
            while cur != -1:
                path.append(cur); cur = par[cur]
            path.reverse()
            return path, exp
        exp += 1
        if exp > max_expand:
            return None, exp
        for di, dj, cost in MOVES:
            if cost > 5.1:
                continue  # 短线只走正交? 允许对角也行
            ni = i + di; nj = j + dj
            if ni < 0 or ni >= NX or nj < 0 or nj >= NY:
                continue
            k = nj * NX + ni
            if vb[k]:
                continue
            ng = gg + cost
            old = g.get(k)
            if old is None or ng < old - 1e-9:
                g[k] = ng; par[k] = node
                heapq.heappush(heap, (ng, ng, k))
    return None, exp

def route_stub(R, net, pad, width, radius=320.0, outward_min=22.0, max_expand=160000):
    """从 SMD 焊盘打短线+过孔到内层平面（带方向代价抑制锯齿）"""
    t_end = time.time() + 10.0
    b0, b1 = R.build_blocked(net, width)
    b0b, b1b = b0.tobytes(), b1.tobytes()
    viaok_np = R.build_via_blocked()
    vb = b0b if pad['layer'] == 1 else b1b
    lo_i = max(0, int((pad['x'] - radius) / GRID)); hi_i = min(NX - 1, int((pad['x'] + radius) / GRID))
    lo_j = max(0, int((pad['y'] - radius) / GRID)); hi_j = min(NY - 1, int((pad['y'] + radius) / GRID))
    ok_sub = viaok_np[lo_j:hi_j + 1, lo_i:hi_i + 1].copy()
    W = hi_i - lo_i + 1
    if outward_min and pad.get('ref') in ('U3', 'U4'):
        cx, cy = pad['cc']
        dx, dy = cx - pad['x'], cy - pad['y']
        L = math.hypot(dx, dy) or 1.0
        dx /= L; dy /= L
        xs = np.arange(lo_i, hi_i + 1) * GRID
        ys = np.arange(lo_j, hi_j + 1) * GRID
        proj = (xs[None, :] - pad['x']) * dx + (ys[:, None] - pad['y']) * dy
        ok_sub &= (proj >= outward_min)
    ok_bytes = ok_sub.tobytes()
    starts = [n % NN for n in endpoint_nodes(R, pad, b0b, b1b)]
    if not starts:
        si0 = dict(pad['si']); si0['w'] = si0['w'] + 10.0; si0['h'] = si0['h'] + 10.0
        starts = [jj * NX + ii for (jj, ii) in cells_in_shape(si0, shrink=0.0)]
    g = {}
    par = {}
    heap = []
    push = heapq.heappush; pop = heapq.heappop
    for sn in starts:
        st = sn * 9 + 8
        g[st] = 0.0; par[st] = -1
        push(heap, (0.0, 0.0, st))
    exp = 0
    while heap:
        gg, _, st = pop(heap)
        if gg > g.get(st, 1e18) + 1e-9:
            continue
        node, d = divmod(st, 9)
        j, i = divmod(node, NX)
        if gg >= 8.0 and lo_i <= i <= hi_i and lo_j <= j <= hi_j and ok_bytes[(j - lo_j) * W + (i - lo_i)] and not vb[node]:
            path = []
            cur = st
            while cur != -1:
                path.append(cur // 9); cur = par[cur]
            path.reverse()
            return path, exp
        exp += 1
        if exp > max_expand:
            return None, exp
        if (exp & 4095) == 0 and time.time() > t_end:
            return None, -exp
        for m in range(8):
            di, dj, cost = MOVES[m]
            if d != 8:
                diff = (m - d) % 8
                if diff > 4: diff = 8 - diff
                if diff > 2:
                    continue
                cost += TURN_COST[diff]
            ni = i + di; nj = j + dj
            if ni < 0 or ni >= NX or nj < 0 or nj >= NY:
                continue
            k = nj * NX + ni
            if vb[k]:
                continue
            if di and dj:
                if vb[j * NX + ni] or vb[nj * NX + i]:
                    continue
            ng = gg + cost
            nn = k * 9 + m
            old = g.get(nn)
            if old is None or ng < old - 1e-9:
                g[nn] = ng; par[nn] = st
                push(heap, (ng, ng, nn))
    return None, exp
