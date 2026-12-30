# 实测 EDA JS API 速查（嘉立创EDA专业版 / lceda-pro）

> 所有签名均在两个样本上实测通过：旧板（4 层，`6b721f3ab474f5b4`）+ STM32F103prj1 板（双层 62 器件，`ba68056f83f6f8e3`，2026-12-25）。调用入口：
> `lceda-pro invoke --session <SID> --code-file <abs.js> --timeout 180000`（**--timeout 单位 ms**），JS 顶层可 `await`、必须 `return`。
> 坐标单位 **mil**，y 向上。`layer` 映射：Top=1、Bottom=2、顶层丝印=3、底层丝印=4、内层1=15、内层2=16、板框=11、多层/通孔=12。
> 口径：**器件 footprint 自带的丝印图形不在任何 getAll 列表里**（`pcb_PrimitiveLine` 只有铜走线 layer1/2，layer3 为 0 条）；顶层丝印只由 Attribute + String 构成。详见 `silk-placement-guide.md`。

## 1. 文档与查询
| 调用 | 说明 |
|---|---|
| `await eda.pcb_Document.save()` | 保存工程（返回布尔） |
| `await eda.pcb_Drc.check(false, false, true)` | 返回分组数组 `[{name, count, items}]`；空数组/全 0 = 无错 |
| `await eda.pcb_Document.getRatlines({cursor})` | 分页；`items[].length` 很小(≈0)为零长伪飞线；有 `hasMore/nextCursor` |
| `await eda.pcb_Document.zoomToBoardOutline()` | 视图回整板 |
| `await eda.dmt_EditorControl.zoomTo(x*100, y*100, scale, tabId)` | x/y 为数据坐标×100；scale≈显示百分比；tabId 取自 `getSplitScreenTree()` |
| `eda.pcb_Primitive*.getAll()` | 返回数组（对象方法形如 `s.getState_X()`；异步修改用 `s.toAsync()` → `setState_*` → `await done()`） |

## 2. 器件 / 焊盘 / 属性
| 调用 | 说明 |
|---|---|
| `const cs = await eda.pcb_PrimitiveComponent.getAll()` | 器件；`c.designator` 为位号 |
| `const a = c.toAsync(); a.setState_X(x); a.setState_Y(y); a.setState_Rotation(r); await a.done()` | 移动/旋转器件（示例见 `apply_layout.js`） |
| `await eda.pcb_PrimitivePad.create(12, name, x, y, rot, ['ELLIPSE',d,d], '', hole, 0,0,0,false,0,null,null,null,false)` | 安装孔：非金属化且**无网络**时第 7 参传 `''`，第 8 参 `['ROUND',126]` 为孔；`d=126` mil(≈3.2mm) |
| `await eda.pcb_PrimitiveAttribute.getAll()` | 位号/参数文本：`getState_Key/Value/X/Y/Rotation/Layer/FontSize/LineWidth/AlignMode/ValueVisible/KeyVisible`；`toAsync()` 后**全套 `setState_X/Y/Rotation/AlignMode/FontSize/LineWidth/ValueVisible/Mirror`** 可改（位号是 `Key==='Designator'`；默认 fs45，宽≈0.69·fs·字数，rot90 向上延伸） |
| `await eda.pcb_PrimitiveString.getAll()` | 自建丝印文本：`getState_PrimitiveId/Text/X/Y/Layer/FontSize/AlignMode/Rotation/LineWidth`；`delete(ids)` 清空（本板 34 条 ~1.9 s 全删全建） |
| 全量统计（本板基线） | `pcb_PrimitiveLine` 475（layer1 407/layer2 68）、`Via` 20、`Pad` 207（layer1 130/layer12 77）、`Component` 62、`Attribute` 194、`String` 34、`Pour` 2、`Poured` 2、`Region` 4、`Polyline` 1（layer11） |

## 2A. 器件进 PCB（原理图→PCB 桥接，2026-12-19 MSPM0 板实测）
> 空工程把原理图 47 器件/279 网络脚整体搬进 PCB 的实测正路。此前认为"importChanges / pcb_Net.setNetlist / PCB 直建焊盘"三条路不通，结论已被推翻——正路是 **`pcb_PrimitiveComponent.create` 网表引用放置 + 逐 pad `setState_Net`**（6.3 s 完成 47 器件全量）。

| 调用 | 说明 |
|---|---|
| `await eda.lib_Device.searchByProperties({ supplierId: 'C25804' }, undefined, undefined, undefined, 5, 1)` | 按 LCSC 料号反查系统库器件，返回 `[i].uuid` |
| `await eda.lib_LibrariesList.getSystemLibraryUuid()` | 系统库 uuid（实测 `0819f05c…`），与器件 uuid 组成引用 |
| `await eda.pcb_PrimitiveComponent.create({ libraryUuid, uuid }, 1, x, y, rot, false)` | **放置器件**。第 1 参是 `{libraryUuid, uuid}` 对象（**不接受裸 uuid 字符串**）；两种来源：① 系统库检索结果 + `getSystemLibraryUuid()`；② **同工程原理图网表**：`{libraryUuid: 网表.projectId, uuid: components[gge].props.Device}`（推荐，位号随库自动带）。返回 IPCB_PrimitiveComponent |
| `comp.getState_Designator()` / `toAsync().setState_Designator('R1')` + `await done()` | 位号读/写；库默认位号（如 F1 库默认 U1）必须显式改写，否则位号冲突 |
| `await comp.getAllPins()` | 器件全部焊盘图元；`p.getState_PadNumber()` / `p.getState_Net()` |
| `const pa = p.toAsync(); pa.setState_Net('+3V3'); await pa.done()` | **焊盘挂网络（beta，仅在 PCB 编辑器可用）**；空串/undefined 清网络。这是逐脚灌网表的唯一正路 |
| `await eda.pcb_PrimitiveComponent.delete([primId])` | 删器件（测试残留清理） |
| `await eda.dmt_EditorControl.openDocument(uuid)` + `waitForDocumentReady(uuid, 60000)` | 打开 PCB 文档是画布 API 前置；第 2 参名是 **`timeoutMs`（数字）**，传 `{timeout:…}` 会报 INVALID_PARAM |

批量流程（实测脚本：`.workbuddy/tmp/schwork/v03_place_all.js` + `gen_v03_data.py`）：
1. 原理图网表导出为 JLCEDA JSON（`sch_Netlist.getNetlistFile`，UTF-8 解码）→ `components[gge].pinInfoMap` 即 引脚号→网络。
2. Python 生成数据（位号/Device uuid/料号/每脚网络），JS 循环：`create`（网表引用优先，料号反查兜底）→ `setState_Designator` → 逐 pad `setState_Net` → done。
3. **回读比对**：`getAll()` + `getAllPins()` 逐脚 net 与网表 diff（47 器件 MISSING=0 EXTRA=0 MISMATCH=0）→ `pcb_Document.save()`。
4. NC/悬空脚（pinInfoMap net 为空串）不挂网即可，`getAllNetsName` 会自动收录新网络名。

## 3. 走线 / 过孔（必须完整参数）
```js
await eda.pcb_PrimitiveLine.create(net, layerNum, x1, y1, x2, y2, width, false);
// layerNum: 1=顶层, 2=底层（内部 0/1 层 → +1）
await eda.pcb_PrimitiveVia.create(net, x, y, 11.8, 23.6, 0, null, null, false);
// 钻孔半径? 实测参数位依次为 钻孔径11.8、外径23.6（mil）；缺参 → 过孔不并网 → 0 长飞线 + Connection Error
await eda.pcb_PrimitiveLine.delete(ids);   // 单次删不干净，需循环到 0
await eda.pcb_PrimitiveVia.delete(ids);
```
- 统计：`pcb_PrimitiveLine.getAll().length` / `pcb_PrimitiveVia.getAll().length`（共线会合并，数量略小于推送数属正常）。

## 4. 铺铜 / 区域 / 板框
```js
const ps = await eda.pcb_PrimitivePour.getAll();   // 每条有 getState_Net/Layer/PrimitiveId/Polygon
await p.rebuildCopperRegion();                       // 异步生效，之后等 5~6 s
```
- **矩形多边形**：`['R', x, y, w, h, 0, 0]` 中 `x,y` 是**上边起点**、向 −y 延伸；整板 = `['R',0,3937,3937,3937,0,0]`。
- 状态判据以 `PrimitivePour.getAll()` + `pcb_Drc.check` 为准；`pcb_PrimitiveFill`/`PrimitivePoured` 计数为 0 不代表没铜。
- 禁布区：
```js
const poly = eda.pcb_MathPolygon.createPolygon(['CIRCLE', x, y, 118]);  // R=118mil≈Ø6mm
const r = await eda.pcb_PrimitiveRegion.create(12, poly, [5, 7], 'MH1_KEEP', 0, false);
```
  `[5,7]` = 禁止铺铜/禁止布线类规则；创建后必须重建铺铜才出现无铜环。
- 板框（layer=11 的 Polyline，不是 Line）：
```js
const p = (await eda.pcb_PrimitivePolyline.getAll()).find(q => q.getState_Layer() === 11);
const poly = eda.pcb_MathPolygon.createPolygon([x0,y0,'L', x1,y1, ...]); // 扁平折线，闭合
const q = p.toAsync(); q.setState_Polygon(poly); await q.done();
```
  圆角 R2mm = 78.740157 mil，每角 16 段拟合；改后重建铺铜让铜皮按圆角裁剪。

## 5. 丝印文本
```js
await eda.pcb_PrimitiveString.create(
  layer,        // 3=顶层丝印, 4=底层丝印
  x, y, text,
  'default',    // font
  fontSize,     // 例 30 / 22
  lineWidth,    // 例 5 / 4
  alignMode,    // 3=左下对齐
  rotation,     // 0 或 90(逆时针竖排)
  false,        // reverse
  0,            // expansion
  false,        // mirror
  false         // primitiveLock
);
await eda.pcb_PrimitiveString.delete(ids);  // 删除（先 getAll 取 getState_PrimitiveId）
```
- 读取：`getAll()` → `getState_Text/X/Y/Layer/FontSize/AlignMode/Rotation/LineWidth`，用于核对是否压线。
- **alignMode 实测含义**（2026-12-25）：
  - `3 = LEFT_BOTTOM`：锚 ≈ 墨迹左下角（向右/向上长）——标题块、图例用；
  - `6 = CENTER_BOTTOM`：锚 x = 墨迹中心（窄字符/`+` 会偏 ±10 mil，要中心落 px 就锚 px+10）；锚 y 在墨迹底边**下方** 4~9 mil，墨迹在锚上方 ≈0.85×fs（居中于焊盘：锚 y = pady−11）；
  - `9 = RIGHT_BOTTOM`：锚 x 在墨迹右缘外侧 2~3 mil（右对齐到带右界 xr：锚 xr+3）。
- 字宽估算：ASCII ≈0.6~0.69×fs/字（P/G/数字 0.69，`+` ~0.55）；CJK ≈1.0×fs/字；墨迹高 ≈0.85×fs。紧凑带最小 fs24。
- 丝印不参与 DRC；验收靠截图目检，方法/模板/检查清单见 `silk-placement-guide.md`。

## 6. 制造数据导出
```js
// 方法在原型上，Object.keys 看不到；直接调（返回 File 对象）
const g = await eda.pcb_ManufactureData.getGerberFile('Gerber_开发板', false, 'mm');   // zip
const b = await eda.pcb_ManufactureData.getBomFile('Export_BOM', 'xlsx');               // xlsx
const p = await eda.pcb_ManufactureData.getPickAndPlaceFile('Pick_Place', 'xlsx', 'mm');
// 返回 File：g.size / g.name / g.type / await g.arrayBuffer()
```
- `getGerberFile(fileName, silk=false, unit='mm', fmt={integerNumber:4,decimalNumber:5}, drillOpts={metallicDrillingInformation:true,nonMetallicDrillingInformation:true,drillTable:true,flyingProbeTestingFile:true}, layerConfigs, objectConfigs)`；layerConfigs/objectConfigs 留空 = 默认全层全对象（含 BoardOutline/BoardCutout/CopperFilled/ComponentSilkscreen 等）。返回 zip 实测 15 条目：GTL/GBL/GTO/GBO/GTS/GBS/GTP/GKO/GDL/GDD + `Drill_PTH_Through.DRL` + `Drill_NPTH_Through.DRL` + `Drill_PTH_Through_Via.DRL` + `FlyingProbeTesting.json` + `PCB下单必读.txt`。
- `getBomFile(fileName, 'xlsx', template?, filter?, tableAttrKeys?, ...)`：默认模板；xlsx 第一行 `No.|Quantity|Comment|Designator|Footprint|Value|Manufacturer Part|Manufacturer|Supplier Part|Supplier`。
- `getPickAndPlaceFile(fileName, 'xlsx', 'mm')`：**返回的 File.name 是传入名、不带扩展名** → 落盘自己补 `.xlsx`；列：Designator/Device/Footprint/Mid X/Mid Y/Ref X/Ref Y/Pad X/Pad Y/Pins/Layer/Rotation/SMD/Comment/Value/Type/Supplier/Datasheet。
- 脚本内把 `arrayBuffer` 每 8192 字节 `String.fromCharCode.apply(null, sub)` 拼 `btoa` 成 base64 返回 `{name,size,type,b64}`；本地 `base64.b64decode` 后断言 `len==size` 写盘（模板 `scripts/export/export_manufacture.js`）。
- 落盘后核验：`zipfile.testzip() is None`；GTO 大小/内容随丝印更新；BOM 行数=项数+1；PnP 行数=器件数+1。
- 文件被占用 → 写 `_最新` 文件名并告知用户。

## 7. 工具脚本（本次工作目录内）
| 文件 | 作用 |
|---|---|
| `t_clear_all.js` | 分批删全部 Line/Via，返回 `left`，循环到 0 |
| `t_final.js` | save → 遍历 pour `rebuildCopperRegion` → 等 6 s → save → 计数 + DRC + 飞线 |
| `t_final2.js` | t_final + 安装孔/区域数量回读 |
| `t_silk.js` / `t_silk_adj.js` | 创建丝印文本 / 移动文本与位号 |
| `t_region1.js` / `t_region3.js` | 创建 Ø6 禁布区（1 个 / 其余 3 个 + 重建铺铜 + DRC） |
| `t_outline.js` | 板框改 R2 圆角 |
| `t_hole1.js` / `t_hole3.js` | 创建 M3 安装孔（首个验证 / 其余 3 个 + save） |
| `t_exp_g.js` / `t_exp_b.js` / `t_exp_p.js` | 导出 Gerber / BOM / 坐标 |
| `t_zc.js` / `t_zoom.js` / `probe_*.js` | 视图控制 / 整板 / API 探测模板 |

## 8. 探测模板（原型链）
```js
const out = {};
let p = eda.<对象>, names = [];
while (p && p !== Object.prototype) { names = names.concat(Object.getOwnPropertyNames(p)); p = Object.getPrototypeOf(p); }
out.names = [...new Set(names)];
return out;
```

## 9. 截图 / 坐标标定（2026-12-25 实测）
```js
await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbUuid, 60000);
await eda.pcb_Document.zoomToBoardOutline();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1500, r));
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(); // PNG Blob（画布当前可见区）
const buf = new Uint8Array(await img.arrayBuffer()); // 分块 btoa 返回
```
- 有效；`zoomToRegion` 出白帧（无效）；`zoomTo(x*100,y*100,scale,tabId)` 备用。
- **标定必须每次从截图算**：紫红板框像素条件 `r>110 && b>110 && g<90 && abs(r-b)<120` 取 bbox `(px0,px1,py0,py1)` → `sx=(px1-px0)/板宽mil, sy=(py1-py0)/板高mil`，坐标变换 `px=px0+x*sx, py=py1-y*sy`（y 向上）。本板 2452×1258 截图标定 ≈0.4978。
- 取色判丝印黄：`r>200 && g>160 && b<110`；**画布网络名叠加层也是黄字**（沿走线斜体），不能靠颜色区分，只能按"是否带底框/与 attrs 表比对/关掉网络名显示"识别。
- `zoomToBoardOutline` 后窗口若被最小化会出旧帧/报错 → 先 `lceda-pro activate`。

## 10. DRC 错误结构（自适应加粗用）
```js
const d = await eda.pcb_Drc.check(false, false, true) || [];
// d: [{ name:'Clearance Error', count, items:[ { name:'Track-Track'|'SMD Pad-Track'|'Track-Via'…,
//        list:[ { explanation:{ param:{ minDistance:'>= 3mil', shouldBe:'>= 4mil' } },
//                 objs:[hashA, hashB] } ] } ] }]
```
- `objs[i]` 对 Track 即 `line.getState_PrimitiveId()`；Pad/Via 的 hash 查不到线 → 跳过只缩线。
- `param` 值是**字符串**，取数用 `/[0-9]+(\.[0-9]+)?/`；回缩量 `delta = 2*(shouldBe−minDistance)+margin`。
- 本轮（STM32F103prj1，双层 1oz）实测规则：线-线 ≥4 mil、SMD 焊盘-线 ≥6 mil、过孔-线 ≥6.9 mil、孔-线 ≥6 mil。
