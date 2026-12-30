// export_manufacture.js — Gerber / BOM / 坐标 三件套导出（2026-12-25 实测）
// 把 pcbUuid 与三个文件名改成实际值；返回 {g:{name,size,type,b64}, b:{...}, p:{...}}
// 注意：getPickAndPlaceFile 返回的 File.name 是传入名（无扩展名），落盘要补 .xlsx
const pcbUuid = 'ba68056f83f6f8e3';
await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbUuid, 60000);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 300, r));
async function toB64(file) {
  if (!file) return null;
  const buf = new Uint8Array(await file.arrayBuffer());
  let bin = '';
  for (let i = 0; i < buf.length; i += 8192) bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
  return { name: file.name, size: buf.length, type: file.type, b64: btoa(bin) };
}
const out = {};
try { out.g = await toB64(await eda.pcb_ManufactureData.getGerberFile('Gerber_prj1', false, 'mm')); }
catch (e) { out.ge = String(e).slice(0, 300); }
try { out.b = await toB64(await eda.pcb_ManufactureData.getBomFile('BOM_prj1', 'xlsx')); }
catch (e) { out.be = String(e).slice(0, 300); }
try { out.p = await toB64(await eda.pcb_ManufactureData.getPickAndPlaceFile('Pick_Place', 'xlsx', 'mm')); }
catch (e) { out.pe = String(e).slice(0, 300); }
return out;
