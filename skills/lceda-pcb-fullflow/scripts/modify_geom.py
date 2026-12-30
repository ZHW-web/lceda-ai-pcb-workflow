# -*- coding: utf-8 -*-
# 按新摆放更新 pcb_geom2.out（备份在 pcb_geom2_v1.out）：
#  J1 右移 +97 (丝印左沿 x=-87 -> +10 贴合板左边)
#  J2 旋转 +90 并移到 (101,1150)（进线口朝左/外，丝印左沿 x=10）
#  J3 下移 -265 到 (3550,285)（插口前缘 y=275 -> 10 贴合板下边）
#  R25 从 (3420,350) 移到 (3420,660)（原位置与J3实体冲突）
import json, copy
G = json.load(open('pcb_geom2_v1.out'))['value']
lst = G['list']
def get(ref):
    for c in lst:
        if c['ref'] == ref: return c
    raise KeyError(ref)

# --- J1 +97 x
j1 = get('J1')
j1['x'] += 97
for p in j1['pads']:
    p['x'] += 97

# --- J2 rotate +90 CCW about old center, then translate to (101,1150)
j2 = get('J2')
ocx, ocy = j2['x'], j2['y']
ncx, ncy = 101.0, 1150.0
for p in j2['pads']:
    dx, dy = p['x'] - ocx, p['y'] - ocy
    p['x'] = ncx + (-dy)
    p['y'] = ncy + (dx)
j2['x'] = ncx; j2['y'] = ncy; j2['rot'] = 90

# --- J3 dy = -265
j3 = get('J3')
j3['y'] -= 265
for p in j3['pads']:
    p['y'] -= 265
    if p['pad'][0] == 'POLYGON':
        pts = p['pad'][1]
        pend = None
        k = 0
        # 结构: [x,y,'L', x,y,x,y,...] 数值两两一组 (x,y)；'L' 等字符串原样保留
        out = []
        pend = None
        for tok in pts:
            if isinstance(tok, (int, float)):
                if pend is None:
                    pend = tok
                else:
                    out.append(pend); out.append(tok - 265); pend = None
            else:
                if pend is not None: raise ValueError('odd numeric')
                out.append(tok)
        if pend is not None: raise ValueError('odd numeric at end')
        p['pad'][1] = out

# --- R25 dy = +310
r25 = get('R25')
r25['y'] += 310
for p in r25['pads']:
    p['y'] += 310

json.dump({'ok': True, 'value': {'moved': G.get('moved'), 'list': lst}}, open('pcb_geom2.out', 'w'))
for ref in ['J1','J2','J3','R25']:
    c = get(ref)
    print(ref, 'center', (round(c['x'],1), round(c['y'],1)), 'rot', c['rot'])
    for p in c['pads']:
        print('   ', p['n'], round(p['x'],1), round(p['y'],1), p['net'], p['pad'][0], p.get('layer'))
