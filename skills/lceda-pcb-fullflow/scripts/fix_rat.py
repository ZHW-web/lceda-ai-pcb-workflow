# 飞线驱动重建：EDA 为唯一事实源 —— 严格审计 -> 按网拆除 -> 重打桩线 -> 逐条重布（即时上屏）
import json, os, math, time, sys, subprocess
from collections import defaultdict
import route_stm32 as rm
from router import Router, route_connection, commit_geometry, route_stub, load, NX, GRID, zpoly
from audit_strict import audit_strict

HERE = os.path.dirname(os.path.abspath(__file__))
SESSION = 'ebfd9b24-c5e0-435a-ac9a-ce80c564db20'
os.environ['HW'] = '1.6'
EXP = int(os.environ.get('EXP', '1600000'))
SECP = float(os.environ.get('SECP', '15'))
ROUNDS = int(os.environ.get('ROUNDS', '4'))
SKIP = {'GND', '__NC__'}          # 铺铜会连 / 无网络
PROTECT = {'+5V', 'VBUS', 'GND', '+3V3'}

env = dict(os.environ, MSYS_NO_PATHCONV='1')

def invoke_js(js, fn='92_fix.js', timeout=180):
    open(os.path.join(HERE, 'pcbjs', fn), 'w', encoding='utf-8').write(js)
    r = subprocess.run(['lceda-pro', 'invoke', '--session', SESSION, '--code-file', 'pcbjs/' + fn],
                       capture_output=True, text=True, cwd=HERE, env=env, timeout=timeout)
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]
    return json.loads(tail[tail.find('{'):tail.rfind('}') + 1])['value']

def eda_export():
    v = invoke_js(open(os.path.join(HERE, 'export_copper.js'), encoding='utf-8').read(), '92_export.js', timeout=240)
    segs = [dict(net=n, layer=l - 1 if l in (1, 2) else l, x1=x1, y1=y1, x2=x2, y2=y2, w=w, cid=-2)
            for n, l, x1, y1, x2, y2, w in v['segs']]
    vias = [dict(net=n, x=x, y=y, cid=-2) for n, x, y in v['vias']]
    return segs, vias

def eda_delete_nets(nets):
    arr = json.dumps(list(nets))
    js = '''
const NETS = %s;
const out = { delL: 0, delV: 0, left: 0 };
for (let round = 1; round <= 8; round++) {
  const ls = (await eda.pcb_PrimitiveLine.getAll() || []).filter(l => NETS.includes(l.toAsync().getState_Net()));
  const vs = (await eda.pcb_PrimitiveVia.getAll() || []).filter(v => NETS.includes(v.toAsync().getState_Net()));
  if (!ls.length && !vs.length) break;
  const li = ls.map(l => l.toAsync().getState_PrimitiveId());
  const vi = vs.map(v => v.toAsync().getState_PrimitiveId());
  if (li.length) await eda.pcb_PrimitiveLine.delete(li);
  if (vi.length) await eda.pcb_PrimitiveVia.delete(vi);
  out.delL += li.length; out.delV += vi.length;
  await new Promise(r2 => setTimeout(r2, 400));
}
out.left = (await eda.pcb_PrimitiveLine.getAll() || []).filter(l => NETS.includes(l.toAsync().getState_Net())).length;
return out;
''' % arr
    return invoke_js(js, '92_del.js', timeout=300)

def eda_push(net, chains, vias, w):
    L = ['const out = { ok: 0, err: [] };']
    for ch in chains:
        layer = ch['layer'] if isinstance(ch, dict) else ch[0]
        pts = ch['pts'] if isinstance(ch, dict) else ch[1]
        if pts and not isinstance(pts[0], (tuple, list)):
            pts = list(zip(pts[0::2], pts[1::2]))
        for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
            L.append('try { await eda.pcb_PrimitiveLine.create(%s, %d, %.3f, %.3f, %.3f, %.3f, %.1f, false); out.ok++; } catch (e) { out.err.push(String(e).slice(0,120)); }' % (
                json.dumps(net), 1 if layer == 0 else 2, x1, y1, x2, y2, w))
    for x, y in vias:
        L.append('try { await eda.pcb_PrimitiveVia.create(%s, %.3f, %.3f, 11.8, 23.6, 0, null, null, false); out.ok++; } catch (e) { out.err.push(String(e).slice(0,120)); }' % (
            json.dumps(net), x, y))
    return invoke_js('\n'.join(L) + '\nreturn out;', '92_push.js')

def eda_delete_geo(net, segs, vias):
    """按坐标精确匹配删除 EDA 上某网指定线段/过孔（rip-up 同步）"""
    if not segs and not vias: return dict(ok=1)
    sm = [[round(s['x1'], 2), round(s['y1'], 2), round(s['x2'], 2), round(s['y2'], 2)] for s in segs]
    vm = [[round(v['x'], 2), round(v['y'], 2)] for v in vias]
    js = '''
const NET = %s, SEGS = %s, VIAS = %s;
const out = { delL: 0, delV: 0 };
const near = (a, b) => Math.abs(a - b) < 0.05;
const killL = [], killV = [];
for (const l of (await eda.pcb_PrimitiveLine.getAll() || [])) {
  const q = l.toAsync();
  if (q.getState_Net() !== NET) continue;
  const x1 = q.getState_StartX(), y1 = q.getState_StartY(), x2 = q.getState_EndX(), y2 = q.getState_EndY();
  for (const s of SEGS) {
    if ((near(x1,s[0]) && near(y1,s[1]) && near(x2,s[2]) && near(y2,s[3])) ||
        (near(x1,s[2]) && near(y1,s[3]) && near(x2,s[0]) && near(y2,s[1]))) { killL.push(q.getState_PrimitiveId()); break; }
  }
}
for (const v of (await eda.pcb_PrimitiveVia.getAll() || [])) {
  const q = v.toAsync();
  if (q.getState_Net() !== NET) continue;
  const x = q.getState_X(), y = q.getState_Y();
  for (const s of VIAS) if (near(x,s[0]) && near(y,s[1])) { killV.push(q.getState_PrimitiveId()); break; }
}
if (killL.length) { await eda.pcb_PrimitiveLine.delete(killL); out.delL = killL.length; }
if (killV.length) { await eda.pcb_PrimitiveVia.delete(killV); out.delV = killV.length; }
return out;
''' % (json.dumps(net), json.dumps(sm), json.dumps(vm))
    return invoke_js(js, '92_ripdel.js', timeout=120)

# ---- 本地模型 ----
pads0 = load()
Rf = Router(list(pads0))
pads_full = rm.add_fanout(Rf, pads0)      # 生成 virt 端点 + 全部桩线几何
for p in pads_full:
    if p.get('term') and p['ref'] in ('U1', 'U3') and p['net'] not in rm.PLANE_NETS:
        rm.TIER[p['net']] = min(rm.TIER.get(p['net'], rm.SIG_TIER), 3.5)
rm.TIER['+3V3'] = 3.6
conns = rm.build_conns(pads_full)
fmap = {}
for k, c in enumerate(conns):
    pa = pads_full[c['a']]
    pb = pads_full[c['b']] if c['b'] >= 0 else None
    fmap[(c['net'], pa['id'], pb['id'] if pb else 'VIA')] = k
byid = {p['id']: p for p in pads_full if p.get('term', True)}

# 桩线库：net -> [stub segs]（从全新 add_fanout 收割）
stubs_by_net = defaultdict(list)
for s in Rf.segs:
    if s.get('cid') == -1:
        stubs_by_net[s['net']].append(s)

R = Router(pads_full)
R.segs = []; R.vias = []

cur = dict(segs=[], vias=[], fails=json.load(open(os.path.join(HERE, 'route_result.json')))['fails'], nconns=len(conns))

cid_geom = {}
def sync_geom():
    cid_geom.clear()
    for s in R.segs: cid_geom.setdefault(s.get('cid', -1), []).append((s['x1'], s['y1'], s['x2'], s['y2']))
    for v in R.vias: cid_geom.setdefault(v.get('cid', -1), []).append((v['x'], v['y'], v['x'], v['y']))

def seg_dist(px, py, seg):
    x1, y1, x2, y2 = seg
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0: return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

def redo(bc):
    cc = conns[bc]
    bpa = pads_full[cc['a']]
    bpb = pads_full[cc['b']] if cc['b'] >= 0 else None
    if bpb is None:
        path, _ = route_stub(R, cc['net'], bpa, cc['w'])
        if path:
            cells = [(i * GRID, j * GRID) for j, i in (divmod(n, NX) for n in path)]
            pts = zpoly([(bpa['x'], bpa['y'])] + cells)
            geo = ([dict(layer=0, pts=pts)], [cells[-1]])
            commit_geometry(R, cc['net'], cc['w'], geo[0], geo[1], cid=bc)
            eda_push(cc['net'], geo[0], geo[1], cc['w'])
        return
    r2, _ = route_connection(R, cc['net'], bpa, bpb, cc['w'], max_expand=EXP, max_sec=SECP)
    if r2:
        commit_geometry(R, cc['net'], cc['w'], r2[0], r2[1], cid=bc)
        eda_push(cc['net'], r2[0], r2[1], cc['w'])

def rip_and_sync(bcs):
    """从本地模型和 EDA 同时删除被撕连线的几何"""
    bynet = defaultdict(lambda: ([], []))
    for bc in bcs:
        for s in [s for s in R.segs if s.get('cid', -1) == bc]:
            bynet[s['net']][0].append(s)
        for v in [v for v in R.vias if v.get('cid', -1) == bc]:
            bynet[v['net']][1].append(v)
    for net, (ss, vv) in bynet.items():
        try: eda_delete_geo(net, ss, vv)
        except Exception as e: print('  [ripdel-err]', net, str(e)[:80], flush=True)

def route_and_push(ci, allow_rip=True):
    c = conns[ci]
    net = c['net']; pa = pads_full[c['a']]
    pb = pads_full[c['b']] if c['b'] >= 0 else None
    t0 = time.time()
    ripped = []
    def try_route():
        if pb is None:
            path, exp = route_stub(R, net, pa, c['w'])
            if path is None: return None, exp
            cells = [(i * GRID, j * GRID) for j, i in (divmod(n, NX) for n in path)]
            pts = zpoly([(pa['x'], pa['y'])] + cells)
            return ([dict(layer=0, pts=pts)], [cells[-1]]), exp
        return route_connection(R, net, pa, pb, c['w'], max_expand=EXP, max_sec=SECP)
    res, exp = try_route()
    if res is None and allow_rip:
        ends = [(pa['x'], pa['y'])] + ([(pb['x'], pb['y'])] if pb else [])
        cand = {}
        for cid, segs in cid_geom.items():
            if cid is None or cid < 0: continue
            cc = conns[cid]
            if cc['net'] in PROTECT or cc['net'] == net: continue
            d = min(min(seg_dist(px, py, s) for s in segs) for px, py in ends)
            if d < 100: cand[cid] = d
        for bc in sorted(cand, key=cand.get)[:2]:
            rip_and_sync([bc])
            R.segs = [s for s in R.segs if s.get('cid', -1) != bc]
            R.vias = [v for v in R.vias if v.get('cid', -1) != bc]
            ripped.append(bc)
        sync_geom()
        res, exp = try_route()
    if res is None:
        for bc in ripped: redo(bc)
        sync_geom()
        return dict(ok=False, why='noroute', exp=exp)
    if res[0]:
        v = eda_push(net, res[0], res[1], c['w'])
        if not (v.get('ok') and not v.get('err')):
            for bc in ripped: redo(bc)
            sync_geom()
            return dict(ok=False, why='eda', resp=v)
    commit_geometry(R, net, c['w'], res[0], res[1], cid=ci)
    sync_geom()
    return dict(ok=True, segs=sum(len(c2['pts']) // 2 - 1 for c2 in res[0] if isinstance(c2, dict)), vias=len(res[1]), ripped=ripped, t=round(time.time() - t0, 1))

# ---- 主流程 ----
t0 = time.time()
for rnd in range(1, ROUNDS + 1):
    segs, vias = eda_export()
    print('== round %d: EDA segs=%d vias=%d ==' % (rnd, len(segs), len(vias)), flush=True)
    R.segs = list(segs); R.vias = list(vias)
    pads_now = []
    for p in pads_full:
        if p.get('term', True) and not p.get('virt'):
            pads_now.append(p)
    splits = audit_strict(R.segs, R.vias, pads_now)
    splits = {k: v for k, v in splits.items() if k not in SKIP}
    print('split nets: %d %s' % (len(splits), json.dumps(splits)), flush=True)
    if not splits:
        break
    nets = list(splits)
    del_res = eda_delete_nets(nets)
    print('deleted', json.dumps(del_res), flush=True)
    keep = set(nets)
    R.segs = [s for s in R.segs if s['net'] not in keep]
    R.vias = [v for v in R.vias if v['net'] not in keep]
    # 重打桩线（这些网的 U1/U3 端点需要桩线连接焊盘）
    push_segs = []
    for net in nets:
        for s in stubs_by_net.get(net, []):
            R.segs.append(dict(s, cid=-1))
            push_segs.append(s)
    if push_segs:
        by_net = defaultdict(list)
        for s in push_segs: by_net[s['net']].append(s)
        for net, ss in by_net.items():
            chains = [(0, sum([[s['x1'], s['y1'], s['x2'], s['y2']] for s in ss], []))]
            # 逐段推送（桩线之间不相连，不能合成一条链）
            for s in ss:
                eda_push(net, [(0, [s['x1'], s['y1'], s['x2'], s['y2']])], [], s['w'])
    sync_geom()
    # 目标连线：分裂网的全部连线
    todo = set()
    for net in nets:
        for k, c in enumerate(conns):
            if c['net'] == net: todo.add(k)
    def ln(ci):
        c = conns[ci]
        a = pads_full[c['a']]; b = pads_full[c['b']] if c['b'] >= 0 else a
        return abs(a['x'] - b['x']) + abs(a['y'] - b['y'])
    for ci in sorted(todo, key=ln):
        c = conns[ci]
        r = route_and_push(ci)
        print('  %-5s %-9s->%-9s %s' % (c['net'], pads_full[c['a']]['id'],
              (pads_full[c['b']]['id'] if c['b'] >= 0 else 'VIA'), json.dumps(r, ensure_ascii=False)[:140]), flush=True)

# 终检：EDA 飞线
v = invoke_js('const r = await eda.pcb_Document.getRatlines() || []; return (r.items || r.list || r || []).length;', '92_rat.js')
print('FINAL ratlines:', v, '(%.0fs)' % (time.time() - t0), flush=True)
