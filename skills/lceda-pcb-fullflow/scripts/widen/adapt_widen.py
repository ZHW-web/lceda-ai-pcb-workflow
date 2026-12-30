# -*- coding: utf-8 -*-
# adapt_widen.py — 电源线宽「DRC 反馈自适应加粗」：先一次拉到目标宽 → DRC 报错 → 逐段回缩 → 收敛到 Clearance 0
# 实测（STM32F103prj1 双层板 2026-12-25）：4 轮收敛，0 Clearance，其余 DRC 类别 []; 输出 widen_final_widths.json
#
# 用法：
#   1) 把本文件放到 <板>/work/ ，与下面三个输入同目录：
#      lines_id_cur.json   —— {lines:[{id,net,x1,y1,x2,y2,w}]}  当前全部线段（含 getState_PrimitiveId）
#      pcb_geom_dump3.json —— {lines:[{net,x1,y1,x2,y2,w}]}      加粗前的原始线段宽（用于 "不低于原宽" 底线）
#      改名时同步替换下方 SESSION / PCB_UUID / TARGET。
#   2) python adapt_widen.py
#
# 原理：
#   - 把目标网络线宽先设为 TARGET（可能一次造成上百条 Clearance Error，正常）；
#   - 每轮 save → rebuildCopperRegion → 等 6s → DRC，只处理 name=='Clearance Error'；
#   - 每条错误读 explanation.param.shouldBe / minDistance（字符串如 ">= 4mil" → 正则取首数），
#     delta = 2*(shouldBe-minDistance) + MARGIN；对 objs 中属于目标网络的线段（hash == line id）回缩，不低于原宽；
#   - 直到 clearance==0；若某轮无法再缩（全到原宽）则停止并打印剩余错误。
# 坑：一次性加宽前务必先备份/保留原始宽表；Pad/Via 的 hash 不在 lines 字典里自然跳过（只缩线）。
import json, subprocess, sys, os, re

WORK = os.path.dirname(os.path.abspath(__file__))
SESSION = '<SESSION_ID>'
PCB_UUID = '<PCB_UUID>'
CLI = r'C:\嘉立创PCB\lceda-pro\lceda-pro.exe'
ENV = dict(os.environ, MSYS_NO_PATHCONV='1')

TARGET = {'+5V': 40, '+3V3': 30, 'VBAT_SW': 40, 'VBUS': 40, 'BAT+': 30, 'BAT-': 20}
MARGIN = 0.5


def invoke(jsfile, timeout=180000):
    r = subprocess.run([CLI, 'invoke', '--session', SESSION, '--code-file', jsfile, '--timeout', str(timeout)],
                       capture_output=True, text=True, encoding='utf-8', errors='ignore', cwd=WORK, env=ENV)
    out = (r.stdout or '').strip().split('\n')[-1] if r.stdout else ''
    try:
        return json.loads(out)
    except Exception as e:
        print('INVOKE PARSE FAIL', e, out[:300], r.stderr[:200]); sys.exit(3)


cur = json.load(open(os.path.join(WORK, 'lines_id_cur.json')))['lines']
orig_dump = json.load(open(os.path.join(WORK, 'pcb_geom_dump3.json')))['lines']
used = [False] * len(orig_dump)


def find_orig(l):
    for j, o in enumerate(orig_dump):
        if used[j] or o['net'] != l['net']:
            continue
        if abs(o['x1'] - l['x1']) < 0.06 and abs(o['y1'] - l['y1']) < 0.06 and abs(o['x2'] - l['x2']) < 0.06 and abs(o['y2'] - l['y2']) < 0.06:
            return j
        if abs(o['x2'] - l['x1']) < 0.06 and abs(o['y2'] - l['y1']) < 0.06 and abs(o['x1'] - l['x2']) < 0.06 and abs(o['y1'] - l['y2']) < 0.06:
            return j
    return -1


lines = {}
miss = 0
for l in cur:
    j = find_orig(l)
    if j >= 0:
        w0 = round(orig_dump[j]['w'], 2); used[j] = True
    else:
        w0 = l['w']; miss += 1
    lines[l['id']] = dict(net=l['net'], w0=w0, w=l['w'], x1=l['x1'], y1=l['y1'], x2=l['x2'], y2=l['y2'])
print('lines', len(lines), 'orig width lookup miss', miss)
pow_ids = [i for i, l in lines.items() if l['net'] in TARGET]
print('power lines', len(pow_ids))
for i in pow_ids:
    lines[i]['w'] = float(TARGET[lines[i]['net']])

JS = r"""const W = %W%;
const pcbUuid = '%PCB%';
await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbUuid, 60000);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w0', 400, r));
const ls = await eda.pcb_PrimitiveLine.getAll() || [];
let ch = 0;
for (const l of ls) {
  const id = l.getState_PrimitiveId();
  if (W[id] !== undefined && Math.abs(l.getState_LineWidth() - W[id]) > 0.01) {
    const a = l.toAsync(); a.setState_LineWidth(W[id]); await a.done(); ch++;
  }
}
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w1', 300, r));
await eda.pcb_Document.save();
const ps = await eda.pcb_PrimitivePour.getAll() || [];
for (const p of ps) { try { await p.rebuildCopperRegion(); } catch (e) {} }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w2', 6000, r));
await eda.pcb_Document.save();
const d = await eda.pcb_Drc.check(false, false, true) || [];
const errs = []; const others = [];
for (const q of d) {
  if (q.name !== 'Clearance Error') { others.push({ name: q.name, count: q.count }); continue; }
  for (const it of (q.items || q.list || [])) {
    for (const e of (it.list || [])) {
      const p = (e.explanation && e.explanation.param) || {};
      const num = (s) => { const m = String(s || '').match(/[0-9]+(\.[0-9]+)?/); return m ? parseFloat(m[0]) : 0; };
      const objs = e.objs || [];
      errs.push({ a: objs[0] || '', b: objs[1] || '', need: num(p.shouldBe), got: num(p.minDistance), t: it.name });
    }
  }
}
return { changed: ch, clr: errs.length, errs: errs.slice(0, 400), others: others };
"""


def run_js(changed_map):
    js = JS.replace('%W%', json.dumps(changed_map)).replace('%PCB%', PCB_UUID)
    p = os.path.join(WORK, 'pcb65_adapt.js')
    open(p, 'w', encoding='utf-8').write(js)
    r = invoke(p)
    if not r.get('ok'):
        print('INVOKE ERR', str(r)[:400]); sys.exit(4)
    return r['value']


for it in range(1, 21):
    W = {i: round(lines[i]['w'], 2) for i in pow_ids}
    v = run_js(W)
    clr, errs, others = v['clr'], v['errs'], v['others']
    print(f"--- iter {it}: changed {v['changed']} clearance {clr} others {others}")
    if clr == 0:
        break
    changed = 0
    for e in errs:
        deficit = max(0.0, e['need'] - e['got'])
        if deficit <= 0:
            deficit = 0.5
        delta = 2 * deficit + MARGIN
        for key in ('a', 'b'):
            l = lines.get(e[key])
            if not l or l['net'] not in TARGET:
                continue
            nw = max(l['w'] - delta, l['w0'])
            if nw < l['w'] - 0.01:
                l['w'] = nw; changed += 1
    print('   adjusted', changed)
    if changed == 0:
        print('   NO CHANGE POSSIBLE, remaining errors:')
        for e in errs[:20]: print('     ', e)
        break
    for i in pow_ids:
        lines[i]['w'] = round(lines[i]['w'], 2)

final = {}
for i in pow_ids:
    final.setdefault(lines[i]['net'], {})
    w = round(lines[i]['w'], 2)
    final[lines[i]['net']][w] = final[lines[i]['net']].get(w, 0) + 1
print('final width distribution:', json.dumps(final, ensure_ascii=False))
json.dump({i: lines[i]['w'] for i in pow_ids}, open(os.path.join(WORK, 'widen_final_widths.json'), 'w'))
