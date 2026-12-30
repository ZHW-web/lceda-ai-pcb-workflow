# -*- coding: utf-8 -*-
# 生成推送到嘉立创EDA PCB 的 JS 脚本批次（器件微调/走线/过孔）
import json, os, math
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'pcbjs')
os.makedirs(OUT, exist_ok=True)
for f in os.listdir(OUT):
    os.remove(os.path.join(OUT, f))

from router import PART_MOVES

def w(name, code):
    open(os.path.join(OUT, name), 'w', encoding='utf-8').write(code)

res = json.load(open(os.path.join(HERE, 'route_result.json')))
segs = res['segs']
vias = res['vias']
print('segs', len(segs), 'vias', len(vias), 'fails', len(res['fails']))

# 1) moves
L = ['const MOVES = %s;' % json.dumps(PART_MOVES), 'const out = { moved: 0, bad: [], notfound: [] };',
     'const cs = await eda.pcb_PrimitiveComponent.getAll();',
     'for (const c of cs) {',
     '  const p = MOVES[c.designator];',
     '  if (!p) continue;',
     '  try { const a = c.toAsync(); a.setState_X(p[0]); a.setState_Y(p[1]); await a.done(); out.moved++; } catch (e) { out.bad.push([c.designator, String(e)]); }',
     '}',
     'await new Promise(r => setTimeout(r, 600));',
     'await eda.pcb_Document.save();',
     'return out;']
w('00_moves.js', '\n'.join(L))

# 2) lines
LB = 180
for bi in range(0, len(segs), LB):
    ch = segs[bi:bi + LB]
    L = ['const A = %s;' % json.dumps([[s['net'], 1 if s['layer'] == 0 else 2, round(s['x1'], 3), round(s['y1'], 3), round(s['x2'], 3), round(s['y2'], 3), s['w']] for s in ch]),
         'const out = { ok: 0, err: [] };',
         'for (const a of A) {',
         '  try { await eda.pcb_PrimitiveLine.create(a[0], a[1], a[2], a[3], a[4], a[5], a[6], false); out.ok++; } catch (e) { if (out.err.length < 8) out.err.push([a[0], String(e)]); }',
         '}',
         'return out;']
    w('10_lines_%03d.js' % (bi // LB + 1), '\n'.join(L))

# 3) vias
VB = 150
for bi in range(0, len(vias), VB):
    ch = vias[bi:bi + VB]
    L = ['const A = %s;' % json.dumps([[v['net'], round(v['x'], 3), round(v['y'], 3)] for v in ch]),
         'const out = { ok: 0, err: [] };',
         'for (const a of A) {',
         '  try { await eda.pcb_PrimitiveVia.create(a[0], a[1], a[2], 11.8, 23.6, 0, null, null, false); out.ok++; } catch (e) { if (out.err.length < 8) out.err.push([a[0], String(e)]); }',
         '}',
         'return out;']
    w('20_vias_%03d.js' % (bi // VB + 1), '\n'.join(L))
print('files', len(os.listdir(OUT)))
