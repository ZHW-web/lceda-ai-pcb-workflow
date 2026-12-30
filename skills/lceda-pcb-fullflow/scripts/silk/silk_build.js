// silk_build.js — 丝印文字「单一真相源」重建模板（幂等：先删全部 String 再全建）
// 用法：把下面 __C__ 换成 Python 生成的 JSON 表 [[text, fs, x, y, alignMode], ...]；
//      把 pcbUuid 换成目标 PCB 文档 uuid。改坐标 = 只改 C 表 → 重跑本脚本 → save。
// 实测：34 条重建 ≈1.9s，返回 {"del":34,"ok":34,"err":[],"total":34}
const pcbUuid = 'ba68056f83f6f8e3';
const C = __C__;
await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbUuid, 60000);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 300, r));
const out = { del: 0, ok: 0, err: [] };
// 1) 删掉全部旧丝印字符串（含上一版/测试串）
const old = await eda.pcb_PrimitiveString.getAll() || [];
if (old.length) {
  try { await eda.pcb_PrimitiveString.delete(old.map(s => s.getState_PrimitiveId())); out.del = old.length; }
  catch (e) { out.err.push('del ' + String(e).slice(0, 100)); }
}
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w2', 200, r));
// 2) 全量重建：layer=3 顶层丝印；lineWidth=6；alignMode 3=左下/6=底中/9=右下
for (const [text, fs, x, y, al] of C) {
  try {
    const r = await eda.pcb_PrimitiveString.create(3, x, y, text, 'default', fs, 6, al, 0, false, 0, false, false);
    if (r) out.ok++; else out.err.push('null ' + text);
  } catch (e) { out.err.push(text + ' ' + String(e).slice(0, 80)); }
}
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w3', 400, r));
await eda.pcb_Document.save();
out.total = (await eda.pcb_PrimitiveString.getAll() || []).length;
return out;
