# -*- coding: utf-8 -*-
# 适配新摆放（J1/J2/J3/R25）：清理受影响走线；J3 细间距信号焊盘先做扇出（仿原方案），再重布
import json, math, sys, time
sys.path.insert(0, '.')
from router import Router, route_connection, commit_geometry, route_stub, load, W_DEF
from pcbgeo import pad_short, GRID, NX
import route_main as RM

res = json.load(open('route_result_final3_bak.json'))
segs = list(res['segs']); vias = list(res['vias'])

DROP_NETS = {'USB_DP_CONN', 'USB_DM_CONN', 'USB_CC1', 'USB_CC2', 'VIN_12V'}
def keep_seg(s):
    if s['net'] in DROP_NETS: return False
    if s['net'] == 'VBUS' and s['cid'] in (20, 9001, -1): return False
    if s['net'] == 'GND':
        if s['cid'] in (238, 239): return False
        # J3 旧 GND SMD 焊盘短桩
        if s['cid'] == -1 and abs(min(s['y1'], s['y2']) - 647.4) < 0.5 and max(s['y1'], s['y2']) > 800 and 3300 < min(s['x1'], s['x2']) < 3800:
            return False
    if s['net'] == 'USB_DP_MCU' and s['cid'] == 14: return False
    # PA2 底部斜线穿过 U3.47 扇出末端的小腔，腾出 GND 过孔位置（稍后重布该段）
    if s['net'] == 'PA2' and s['cid'] == 122 and s['layer'] == 1:
        if min(s['x1'], s['x2']) >= 1720 and max(s['x1'], s['x2']) <= 1950 and min(s['y1'], s['y2']) >= 2310 and max(s['y1'], s['y2']) <= 2640:
            return False
    if s['net'] == '+3V3' and s['cid'] == 165:
        pts = {(round(s['x1'],1), round(s['y1'],1)), (round(s['x2'],1), round(s['y2'],1))}
        tail = {(3340.0, 560.0), (3435.0, 465.0), (3435.0, 390.0), (3435.0, 365.0), (3449.7, 350.0)}
        if pts & tail: return False
    return True

def keep_via(v):
    if v['net'] in DROP_NETS: return False
    if v['net'] == 'VBUS' and v['cid'] in (20, 9001, -1): return False
    if v['net'] == 'GND' and v['cid'] in (238, 239): return False
    if v['net'] == 'USB_DP_MCU' and v['cid'] == 14: return False
    if v['net'] == '+3V3' and v['cid'] == 165:
        if (round(v['x'],1), round(v['y'],1)) == (3435.0, 390.0): return False
    return True

b_s, b_v = len(segs), len(vias)
segs = [s for s in segs if keep_seg(s)]
vias = [v for v in vias if keep_via(v)]
print('removed segs', b_s - len(segs), 'vias', b_v - len(vias), '-> kept', len(segs), len(vias), flush=True)

pads = load()
R = Router(pads)
R.segs = segs; R.vias = vias
byid = {p['id']: p for p in pads}

def addseg(net, x1, y1, x2, y2, w=6.0, layer=0, cid=-1):
    R.segs.append(dict(net=net, layer=layer, x1=x1, y1=y1, x2=x2, y2=y2, w=w, cid=cid))

# ---- J3 细间距焊盘扇出（原方案同理：先短线引出到 y=575 的空白区）----
# CC1: A5 直上
addseg('USB_CC1', 3500.8, 382.4, 3500.8, 575.0)
# DM: B7 / A7 直上 + 顶部 y=575 连桥
addseg('USB_DM_CONN', 3520.5, 382.4, 3520.5, 575.0)
addseg('USB_DM_CONN', 3559.8, 382.4, 3559.8, 575.0)
addseg('USB_DM_CONN', 3520.5, 575.0, 3559.8, 575.0)
# DP: A6/B6 从焊盘下方 y=345 连桥（避开中间的 A7 焊盘），再由 B6 直上到 y=575
addseg('USB_DP_CONN', 3540.2, 382.4, 3540.2, 345.0)
addseg('USB_DP_CONN', 3540.2, 345.0, 3579.5, 345.0)
addseg('USB_DP_CONN', 3579.5, 345.0, 3579.5, 382.4)
addseg('USB_DP_CONN', 3579.5, 382.4, 3579.5, 575.0)
# CC2: B5 直上
addseg('USB_CC2', 3618.9, 382.4, 3618.9, 575.0)

# ---- J3 大 GND 焊盘短桩（沿用原方案平移 -265：向上引出到 y=575 后接过孔，远离槽孔区域）----
addseg('GND', 3424.0, 382.4, 3425.0, 575.0, w=8.0, cid=-1)
addseg('GND', 3425.0, 575.0, 3420.0, 565.0, w=8.0, cid=238)
addseg('GND', 3420.0, 565.0, 3400.0, 545.0, w=8.0, cid=238)
R.vias.append(dict(net='GND', x=3400.0, y=545.0, cid=238))
addseg('GND', 3676.0, 382.4, 3675.0, 575.0, w=8.0, cid=-1)
addseg('GND', 3675.0, 575.0, 3700.0, 575.0, w=8.0, cid=239)
R.vias.append(dict(net='GND', x=3700.0, y=575.0, cid=239))

def vpad(pid, x, y, net, layer=1):
    return dict(id=pid, x=x, y=y, layer=layer, net=net, virt=True, term=True,
                si=dict(kind='ELLIPSE', cx=x, cy=y, rot=0.0, w=6.0, h=6.0), cc=(x, y))

fails = []
def do(net, pa, pb, w, cid, max_sec=40):
    t0 = time.time()
    g, exp = route_connection(R, net, pa, pb, w, max_expand=3000000, max_sec=max_sec)
    print('  route', net, pa['id'], '->', pb['id'], 'w', w, 'OK' if g else 'FAIL', 'exp', exp, '%.1fs' % (time.time() - t0), flush=True)
    if g is None:
        fails.append((net, pa['id'], pb['id']))
        return False
    chains, vs = g
    commit_geometry(R, net, w, chains, vs, cid=cid)
    return True

# 1) J3 四路 USB 信号：从扇出端点布到各自阻容焊盘
do('USB_CC1', vpad('V_CC1', 3500.8, 575.0, 'USB_CC1'), byid['R21.1'], 6.0, 9541)
do('USB_CC2', vpad('V_CC2', 3618.9, 575.0, 'USB_CC2'), byid['R22.1'], 6.0, 9551)
do('USB_DM_CONN', vpad('V_DM', 3520.5, 575.0, 'USB_DM_CONN'), byid['R23.1'], 6.0, 9531)
do('USB_DP_CONN', vpad('V_DP', 3579.5, 575.0, 'USB_DP_CONN'), byid['R24.1'], 6.0, 9521)

# 2) VIN_12V: J1.1 / J2.1 -> F1.1
f1 = byid['F1.1']
do('VIN_12V', byid['J1.1'], f1, 30.0, 9501)
do('VIN_12V', byid['J2.1'], f1, 30.0, 9502)

# 3) VBUS: C41.1 -> J3.A4B9 / J3.B4A9 (20mil)
c41 = byid['C41.1']
do('VBUS', c41, byid['J3.A4B9'], 20.0, 9510)
do('VBUS', c41, byid['J3.B4A9'], 20.0, 9511)

# 4) 其余 USB 网络连接（排除 J3 直接相关的，已由扇出+上面处理）
conns = RM.build_conns(pads)
target_nets = {'USB_DP_CONN', 'USB_DM_CONN'}
prio = {'USB_DP_CONN': 0, 'USB_DM_CONN': 1}
conns = sorted(conns, key=lambda c: (prio.get(c['net'], 9), c['length']))
for ci, c in enumerate(conns):
    if c['net'] not in target_nets or c['kind'] != 'conn': continue
    pa = pads[c['a']]; pb = pads[c['b']]
    if pa['ref'] == 'J3' or pb['ref'] == 'J3': continue
    cid = {'USB_DP_CONN': 9520, 'USB_DM_CONN': 9530}[c['net']] + ci % 8
    do(c['net'], pa, pb, c['w'], cid)

# 5) R25.1 -> R24.2 (USB_DP_MCU, 6mil)
do('USB_DP_MCU', byid['R25.1'], byid['R24.2'], 6.0, 9560)
# 6) R25.2 -> via(3340,690) (+3V3, 8mil)
do('+3V3', byid['R25.2'], vpad('V3V3_b', 3340.0, 690.0, '+3V3'), 8.0, 9561)

# 7) 补齐原结果里缺失的 GND 短桩：C26.2、R22.2（SMD 地焊盘通过短线+过孔接内层地平面）
def do_stub(pid, cid):
    p = byid[pid]
    w = min(8.0, pad_short(p['si']))
    path, exp = route_stub(R, 'GND', p, w)
    print('  stub', pid, 'OK' if path else 'FAIL', exp, flush=True)
    if path is None:
        fails.append(('GND', pid, 'VIA')); return
    cells = []
    for n in path:
        j, i = divmod(n, NX)
        cells.append((i * GRID, j * GRID))
    pts = []
    for pt in [(p['x'], p['y'])] + cells:
        if not pts or abs(pts[-1][0] - pt[0]) > 1e-6 or abs(pts[-1][1] - pt[1]) > 1e-6:
            pts.append(pt)
    for k in range(len(pts) - 1):
        R.segs.append(dict(net='GND', layer=0, x1=pts[k][0], y1=pts[k][1], x2=pts[k + 1][0], y2=pts[k + 1][1], w=w, cid=cid))
    R.vias.append(dict(net='GND', x=cells[-1][0], y=cells[-1][1], cid=cid))

do_stub('C26.2', 9580)
do_stub('R22.2', 9581)

# 8) U3.23 / U3.47 的 GND 扇出短线末端补过孔（原结果此处悬空，DRC Connection Error）
for pid, cid in (('U3.23', 9582), ('U3.47', 9583)):
    p = byid[pid]
    best = None
    for s in R.segs:
        if s['net'] == 'GND' and s.get('cid') == -1:
            e1 = (s['x1'], s['y1']); e2 = (s['x2'], s['y2'])
            d1 = math.hypot(e1[0] - p['x'], e1[1] - p['y'])
            d2 = math.hypot(e2[0] - p['x'], e2[1] - p['y'])
            if min(d1, d2) <= 20.0:      # 该扇出短线确实从本焊盘引出
                far = e2 if d1 < d2 else e1
                dd = max(d1, d2)
                if best is None or dd > best[0]:
                    best = (dd, far[0], far[1])
    if not best:
        fails.append(('GND', pid, 'FANOUT')); continue
    tx, ty = best[1], best[2]
    pv = dict(id='FAN_' + pid, ref='FAN', n='1', x=tx, y=ty, layer=1, net='GND',
              si=dict(kind='ELLIPSE', cx=tx, cy=ty, rot=0.0, w=8.0, h=8.0), cc=(p['x'], p['y']), term=True, virt=True)
    path, exp = route_stub(R, 'GND', pv, 8.0, radius=200.0)
    print('  fanout-via', pid, 'at', (round(tx, 1), round(ty, 1)), 'OK' if path else 'FAIL', exp, flush=True)
    if path is None:
        fails.append(('GND', pid, 'FANOUTVIA')); continue
    cells = []
    for n in path:
        j, i = divmod(n, NX)
        cells.append((i * GRID, j * GRID))
    pts = []
    for pt in [(tx, ty)] + cells:
        if not pts or abs(pts[-1][0] - pt[0]) > 1e-6 or abs(pts[-1][1] - pt[1]) > 1e-6:
            pts.append(pt)
    for k in range(len(pts) - 1):
        R.segs.append(dict(net='GND', layer=0, x1=pts[k][0], y1=pts[k][1], x2=pts[k + 1][0], y2=pts[k + 1][1], w=8.0, cid=cid))
    R.vias.append(dict(net='GND', x=cells[-1][0], y=cells[-1][1], cid=cid))

# 9) 重布 PA2 被拆除的底段：via(1745,2635) -> via(1945,2315)
def vvia(pid, x, y, net):
    return dict(id=pid, x=x, y=y, layer=12, net=net, virt=True, term=True,
                si=dict(kind='ELLIPSE', cx=x, cy=y, rot=0.0, w=16.0, h=16.0), cc=(x, y))
do('PA2', vvia('V_PA2A', 1745.0, 2635.0, 'PA2'), vvia('V_PA2B', 1945.0, 2315.0, 'PA2'), 6.0, 1220)

out = dict(segs=R.segs, vias=R.vias, fails=fails, nconns=res.get('nconns'))
json.dump(out, open('route_result_v8.json', 'w'))
print('written v8 segs', len(R.segs), 'vias', len(R.vias), 'fails', fails, flush=True)
