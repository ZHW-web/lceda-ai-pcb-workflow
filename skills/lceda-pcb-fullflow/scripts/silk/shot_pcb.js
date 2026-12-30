const pcbUuid = 'ba68056f83f6f8e3';
await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbUuid, 60000);
const out = {};
try {
  const tree = await eda.dmt_EditorControl.getSplitScreenTree ? await eda.dmt_EditorControl.getSplitScreenTree() : null;
  out.tree = JSON.stringify(tree).slice(0, 500);
} catch (e) { out.te = String(e).slice(0, 100); }
try { await eda.pcb_Document.zoomToBoardOutline(); } catch (e) { out.ze = String(e).slice(0, 100); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1500, r));
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage();
if (img) {
  const buf = new Uint8Array(await img.arrayBuffer());
  let bin = ''; for (let i = 0; i < buf.length; i += 8192) bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
  out.b64 = btoa(bin); out.len = buf.length;
}
return out;
