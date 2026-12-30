---
name: lceda-pcb-fullflow
description: >-
  嘉立创EDA专业版（EasyEDA Pro / lceda-pro）从原理图布局到 PCB 绘制、回写、验收、制造输出的
  全链路实操 Skill（项目级，实测可复现）。覆盖：原理图模块化布局与网表校验 → 原理图到 PCB 的
  桥接（网表/封装/几何）→ 4 层叠层与结构件靠边朝外布局 → 自研 A* 栅格布线器与重布 → 几何/连通
  校验 → 经 lceda-pro invoke 回写线与过孔 → API 重建铺铜 + DRC/飞线闭环 → 电源线自适应加粗 →
  顶层丝印标注与避让 → M3 安装孔 / 禁布区 / R2 圆角板框 → Gerber/BOM/坐标导出与核验。
  触发词：嘉立创EDA画板、lceda-pro、原理图布局、PCB 绘制、4 层板布线、API 回写走线、铺铜重建、
  电源线加粗、丝印标注、丝印压字、安装孔、圆角板框、Gerber 导出、PCB 全流程复盘。
  配套：规则红线参考外部项目 staystrongluo-eng/lceda-layout-skill（不随本仓库分发），CLI 基础见 easyeda-cli，原理图视觉规范见 lceda-sch-rules。
---

# 嘉立创EDA 原理图→PCB 全链路实操 Skill（v1.1）

> 实测样本 ①：4 层 100×100 mm 双路 520 编码器直流有刷电机驱动/开发板（114 器件，3937×3937 mil，y 向上）。
> 最终基线：**1371 条走线 / 270 过孔 / 4 块铺铜 / 4 个禁布区 / 4 个 M3 安装孔 / R2 mm 圆角板框；DRC 全 0、飞线 0**。
> 实测样本 ②（2026-12-25，v1.1 新增）：STM32F103prj1 板 80×60 mm 双层（62 器件，3150×2362 mil）——
> **475 线 / 20 过孔 / 2 铺铜 / DRC `[]` / 飞线 0；电源线自适应加粗 4 轮收敛；34 条丝印 3 轮避让闭环；Gerber+BOM+坐标导出**。
> 配套阅读（按需）：
> - `references/technical-manual.md` —— **完整详细技术手册**（数据流、每个阶段的操作、参数、代码、实证输出）。
> - `references/eda-api-reference.md` —— 实测可用的 `eda.*` API 签名与行为（避免重新探测）。
> - `references/pitfalls.md` —— 踩坑清单（症状 → 根因 → 修复 → 证据；P-01~P-59）。
> - `references/silk-placement-guide.md` —— **丝印避让/标注专册**（真实丝印识别、边界量法、锚点墨迹公式、位置模板、目检清单；v1.1 新增）。
> - `scripts/` —— 直接可复用的布线/校验/推送/几何修改脚本；新增 `scripts/silk/`、`scripts/widen/`、`scripts/export/`。

---

## 0. 使用纪律（先读这 6 条）

1. **先停后做**：需求有歧义（孔位、朝向、脚序、圆角）先给出选项让用户拍板，禁止"猜一个闷头做到底"。
2. **一切结论靠回读**：任何"通了/好了/0 错误"必须贴 `validate.py`、`conn_check.py`、`pcb_Drc.check`、`getRatlines` 的真实输出；不接受口头承诺。
3. **备份基线再动手**：重布前先把当前结果另存（如 `route_result_final3_bak.json`）；重布脚本只从**备份基线**跑，不要在上次输出上叠加（会漏删旧线、收集错短桩）。
4. **单步可定位**：一次只改一类东西（先几何/摆位 → 再重布 → 再铺铜 → 再丝印 → 再机械 → 最后导出）；每步 save 并回读计数。
5. **导出前必须重读状态**：任何几何/丝印/机械改动后，Gerber/BOM/坐标都要重新导出并核验（旧文件会静默过期）。
6. **单位纪律**：EDA 内部坐标 = **mil**，y 向上；`1 mm = 39.3701 mil`。视角缩放 `zoomTo` 的 x,y 是「数据坐标×100」的坑见 pitfalls。
7. **长上下文防腐**（防"旧思路"，2026-12-19 定）：每轮动手前先读 `板卡/<板>/状态/progress.json` + `checks.log` 最后 3 条，**不靠会话记忆回忆进度**；任何手算/对照先用脚本打印当前实际值；每轮结论当轮写进 checks.log——下一轮的自己只信文件不信记忆。详见 `references/placement-guide.md` §5。
8. **视觉证据三问**（2026-12-25 新增，P-51）：看任何截图像素/掩膜前先问：①这张图是操作**前**还是**后**截的（核对 mtime）？②图上哪些是**真实丝印**、哪些是画布叠加层（沿走线的斜体网络名不是丝印）？③结论能不能用**定点切片 runs 扫描**复现？答不全就别下结论。丝印验收只认"截图 + 3× 放大逐区目检"，DRC `[]` 不代表丝印合格。

---

## 1. 主流程总览（阶段门禁）

| 阶段 | 核心动作 | 产物 | 出门禁（必须全 PASS） |
|---|---|---|---|
| **S0 环境** | 找 session、确认 PCB 文档 uuid、建工作目录、备份工程 | `work/`、`*.bak` | `lceda-pro invoke` 能返回 `{ok:true}`；PCB 页签可读 |
| **S1 原理图布局** | 图幅/模块框/器件栅格排布/连线；网表逐脚校验。**风格强制遵守 `references/schematic-style.md`（2026-12-19 周工定版：单页分区框 + 框边缘端口式连接，禁跨页/满天飞网络标签）；连线操作强制遵守 `references/s1-wiring-playbook.md`（2026-12-19 周工定版：直桩 wire 直传 net、零 NetLabel；排针修复 SOP；验证三件套）** | `layout*.py`、`gen_wires*.py`、网表比对报告 | 网表 0 错；悬空脚白名单明确；位号与封装 1 脚一致；风格符合 schematic-style.md；连线符合 s1-wiring-playbook.md |
| **S2 桥接** | **器件进 PCB（2026-12-19 v2 工程实测正路 = 系统库路线，详见 pitfalls P-49 / API 参考 §2A）**：①画布用**工程现成 PCB 文档**（createBoard 不生成 PCB 文档；`activateDocument('pcbUuid@projectUuid')` 激活）②`pcb_PrimitiveComponent.create({libraryUuid: sysLib, uuid: Device}, layer, x, y, rot, false)`——sysLib 来自 `getSystemLibraryUuid()`，Device 来自 `searchByProperties({supplierId: LCSC})`；工程库路线 `{libraryUuid: projectId}` **已实测失败** ③`setState_Designator` 改位号 → 逐 pad `setState_Net` 灌网 → 回读逐脚 diff=0 → save。**纪律（防死循环闸门）**：动手前先读 pitfalls P-49 签名表 + 翻旧板脚本尾部拿实锤签名；**禁止在画布上试错签名**——先用**单件探针脚本**验证签名与数据，打印全部入参防 NaN，通过才批量；大批量必带 `--timeout 300000 --code-file` | `b3j_bridge.js`（V-A 结构：纯放置循环，无 cleanup 混裹）、`b2_data.json` | 器件数、位号集合、每个焊盘网络名与网表一致（本次 47/47+279 网回读 0 差异，31s） |
| **S3 叠层与布局** | **摆放方法强制遵守 `references/placement-guide.md`（2026-12-19 定版）：①五步顺序（机械定死件→核心骨架→功能分区→小件→先大后小）②飞线量化评估（总长/交叉数基线→逐项优化→降了才保留→不明显下降为止）③太挤给选项不硬挤（A底面/B底面/C扩框）**；4 层 Top-GND-PWR-Bottom；板框/铺铜域；结构件（连接器）**靠板边朝外**；功能分区；PART_MOVES 微调。**量化规则与通道容量检查遵守 `references/layout-routing-guide.md`（§1.1 escape 容量、§3 量化表：晶振 1~3mm/去耦 ≤2mm/板边距离等）** | `apply_layout.js`、`pcb_geom2.out`、**飞线量化报告（ratsnest 总长+交叉数）** | 连接器开口朝板外、不悬出可焊区；无器件重叠；安装孔/禁布预留；**密脚器件四边逃逸通道容量 ≥ 引脚数（闸机项）**；**飞线交叉数收敛（连续 2 次微调不再明显下降）** |
| **S4 布线** | 自研 A* 栅格布线（双层+通孔）；线宽表；重布受影响网络；LC 特殊扇出。**顺序强制"扇出先行"（layout-routing-guide §1/§4）：①密脚器件 escape routing（含过孔落位预留）→ ②晶振/电源短网 → ③长网（禁穿扇出保留带）；布线顺序按拥挤度代价预估；失败先 rip-up 诊断再重布** | `route_result_vN.json` | `fails=0`，`validate.py` 五项全 0，`conn_check.py` split signal nets=0；**连续 2 轮无净进展强制停（速度红线闸机）** |
| **S5 回写 EDA** | 清旧线/过孔（循环到 0）→ 分批推送线/过孔 → save → 逐个 `rebuildCopperRegion` → 等 5s → save | `pcbjs/*.js`、回读统计 | lines/vias 与结果一致（允许共线合并）；飞线 0；DRC 0 |
| **S5b 加粗**（可选） | 电源线按目标宽一次拉宽 → DRC 反馈逐段回缩（`scripts/widen/adapt_widen.py` 4 轮收敛），或二极管式按规则预留 | `widen_final_widths.json` | Clearance 0、其他 DRC 类别 `[]`、飞线 0 |
| **S6 丝印/机械** | 顶层丝印引脚编号与图例、位号移回板内；**执行强制遵守 `references/silk-placement-guide.md`（v1.1 新增：先核对 allPads.net 再写字；单表 C 为唯一真相源；先量边界再选带；3× 放大目检闭环）**；M3 安装孔 + Ø6 禁布区；R2 圆角板框 | `silk_build.js`（C 表）、`t_region*.js`、`t_outline.js` | 不压焊盘/本体轮廓/位号/邻件外框；标签文本==脚网络；DRC 仍 0；飞线仍 0 |
| **S7 导出验收** | Gerber/BOM/坐标重新导出（`getGerberFile/getBomFile/getPickAndPlaceFile` → File → b64 落盘）；核验 zip、NPTH、GKO、坐标表 | `成果/*` | zip 可读、层齐全、b64 长度==size、板框圆角、孔坐标正确、坐标表新摆位、GTO 已含新丝印 |

---

## 2. 关键技术要点速查

### 2.1 EDA 调用约定（必须）
```bash
export MSYS_NO_PATHCONV=1
W="<工作目录>"
lceda-pro invoke --session <SESSION> --code-file "$W/xxx.js" --timeout 180000 2>/dev/null | tail -1
```
- `--timeout` 是**毫秒**（写 60 会被当 60ms 截断报 REQUEST_TIMEOUT）。
- JS 顶层可 `await`，**必须有 `return`**，返回 `{"ok":true,"value":...}`。
- 长操作（rebuildCopperRegion）内部 `await new Promise(r=>setTimeout(r,5000))` 再回读。
- 截图/激活：`lceda-pro activate` → `sight.py shot --hwnd <hwnd> --from-screen --out "<绝对路径>.png"`，`zoomTo` 后 sleep ~1s。

### 2.2 布局硬规则（结构件）
- **连接器必须贴板边、开口朝板外**：
  - DC 座 J1：中心 (427,560)，开口朝左，丝印左沿切齐板右边线内侧 10 mil。
  - 接线端子 J2：中心 (101,1150)、`rot=90`（绕中心逆时针 90°），进线口朝左；pin1 (101,1051.6)、pin2 (101,1248.4)。
  - Type-C J3：中心 (3550,285)，整体下移 265 mil，插口向下**伸出板下边约 16 mil**。
  - 避让器件：R25 上移到 (3420,660)。
- **摆位改几何文件时**：矩形/圆焊盘改 x/y；`POLYGON` 焊盘顶点必须**数字成对**处理（见 pitfalls #1，写错会把焊盘膨胀到 3000+ mil 堵死整板）。
- 器件微调放 `PART_MOVES`，由 `router.load()` 统一应用到虚拟焊盘坐标，并同步到 `apply_layout.js`/`00_moves.js`。

### 2.3 自研 A* 布线器参数（`scripts/router.py` + `pcbgeo.py`）
| 项 | 值 | 说明 |
|---|---|---|
| 栅格 | `GRID=5.0` mil，`NX=788` | 板 3937 mil；node = `j*NX+i` |
| 板边距 | `EDGE=12.0` mil | 约 0.3 mm |
| 间距余量 | `CLEAR=6.4` mil | 覆盖 0.152 mm 规则 |
| 过孔 | 外径 23.6 mil / 钻孔 11.8 mil | `pcb_PrimitiveVia.create(net,x,y,11.8,23.6,0,null,null,false)` |
| 线宽 | VIN/12V/BUCK_SW/MOTOR=30；LDO_IN/VBUS=20；BUCK_BOOT=10；+3V3=8；信号 6 | mil |
| 代价 | `VIA_COST=55`，`TURN_COST=(0,3,8)` | 抑制换层与阶梯锯齿 |
| 平面网络 | GND、+5V 由内层铺铜连通 | 不参与信号连通判定 |

- 布线入口：`route_connection(R,net,pa,pb,width,max_expand=3000000,max_sec)` → `((chains,vias),exp)`；成功即 `commit_geometry(R,net,width,chains,vias,cid)`。
- 扇出短桩：`route_stub(R,net,pad,width,radius=...,outward_min=22,max_expand=...)`，返回 `(path_nodes, exp)`，`path_nodes` 是顶层平铺 node（`j*NX+i`）。
- 虚拟端点：`layer=1` 走顶层（SMD），`layer=12` 通孔（可换层）；`virt=True` 不计铜。
- 重布流程：`keep_seg/keep_via` 删掉受影响网络的旧线/旧过孔 → 按优先级重布（同网先扇出/短桩，再长连接）→ 输出 `route_result_vN.json`。
- **顺序敏感**：J3 细间距焊盘（0.5 mm pitch）先做短扇出到空白带再布远段；DP 走 `A6→y345 横桥→B6` 避开中间 A7。

### 2.4 校验判据（全 0 才可推送）
```bash
python validate.py route_result_vN.json   # bad width / seg-seg / seg-pad / via / edge = 0
python conn_check.py route_result_vN.json # split signal nets = 0（GND/+5V 平面网络除外）
```
### 2.5 回写 EDA 的硬顺序
1. `t_clear_all.js` 清空 `pcb_PrimitiveLine` / `pcb_PrimitiveVia`，**循环到 `left.lines==0 && left.vias==0`**（单次 delete 删不干净，剩 496 条很常见）。
2. `python push_gen.py` 生成 `pcbjs/`：`00_moves.js`、`10_lines_*.js`（180/批）、`20_vias_*.js`（150/批）。
3. 逐批 invoke，核对 `ok` 数无 `err`。
4. `t_final.js`：save → `rebuildCopperRegion` × 全部 pour → 等 5~6 s → save → 统计 + `pcb_Drc.check(false,false,true)` + `getRatlines`。
5. 判据：`tot=0`（零长伪飞线不算）、`drc=[]`。若 DRC 有 Clearance Error，重跑重建铺铜（旧铜皮残留会导致误报）。

### 2.6 丝印标注（v1.1：完整方法见 `references/silk-placement-guide.md`）
```js
await eda.pcb_PrimitiveString.create(
  layer, x, y, text, 'default', fontSize, lineWidth=6,
  alignMode, rotation, reverse=false, expansion=0, mirror=false, primitiveLock=false
);
// layer=4? 顶层=3；alignMode: 3=LEFT_BOTTOM(墨迹左下角) / 6=CENTER_BOTTOM(墨迹中心 x≈锚x−10，底边≈锚y−4~9) / 9=RIGHT_BOTTOM(右缘≈锚x−3)
// 字宽：ASCII≈0.6~0.69×fs/字，CJK≈1.0×fs/字，墨迹高≈0.85×fs；紧凑带最小 fs24
```
- 位号（Designator）是 `pcb_PrimitiveAttribute`，`toAsync().setState_X/Y/AlignMode/FontSize/Rotation/ValueVisible` 可改。
- **三条铁律**：①只认真实丝印（footprint 本体图形 API 遍历不到；画布斜体网络名是叠加层不进 Gerber；真实丝印=本体图形+Attribute+String）；②丝印不参与 DRC，验收只能靠截图 3× 放大目检；③全部标注只在**一个 C 表** `[[text,fs,x,y,align],…]` 里，脚本"先删全部 String 再全建"（幂等，34 条 ≈1.9 s，模板 `scripts/silk/silk_build.js`）。
- **流程**：核对 `allPads[des][i].net`（J2/J3 中间两脚顺序会反）→ 按优先级选带（焊盘外侧→邻框间空带→本体框内侧→缩字号→换侧）→ 用截图像素切片扫黄 runs 量边界（`r>200&&g>160&&b<110`）→ 空带宽−字宽 ≥8~10 mil → 写表重建 → `shot_now.sh` 截图 + `crop_calib.py` 裁 3× 放大逐区看 → 再跑 DRC 确认 `[]`。
- 经验：排针脚名常见位置在"外框线朝板内一侧空带"（J2/J3：带 2820..2870，fs24 右对齐锚 2873）；要避开旁边去耦电容（C17/C18/C20）的外框；放不下时 J1 BAT± 放入本体框内左侧（HUMAN REVIEW：装配后可能被座子盖）。
- 样例：J1 `1 +12V / 2 GND / 3 GND`（旧板）；prj1 板 34 条见 silk-placement-guide §7。

### 2.6A 电源线自适应加粗（DRC 反馈回缩，`scripts/widen/adapt_widen.py`）
- 直接一次拉宽到目标（本板 +5V/VBUS/VBAT_SW 40、+3V3/BAT+ 30、BAT- 20 mil）→ 常爆上百条 Clearance（本轮 142 条）；
- 循环：save → `rebuildCopperRegion`×全部 → 等 6 s → save → `pcb_Drc.check(false,false,true)`；
  对每条 `Clearance Error` 取 `explanation.param` 的 `shouldBe/minDistance`（字符串正则取数），
  `delta = 2*(shouldBe−minDistance) + 0.5`，对 `objs` 中属于目标网络的线段（hash==`getState_PrimitiveId()`）回缩，**不低于原宽**（坐标容差 0.06 反查旧宽，双向匹配不复用）。本轮 4 轮收敛 clearance 0。
- 完成后必跑统计：`lines/vias/pours/nz/ratTot/drc` 五件套（本轮 475/20/2/0/ratTot 0/drc []）。

### 2.7 机械：M3 孔 / 禁布 / 圆角
- M3 非金属化安装孔：`pcb_PrimitivePad.create(12, 'MH1', x, y, 0, ['ELLIPSE',126,126], '', ['ROUND',126], 0,0,0,false,0,null,null,null,false)`；孔径 126 mil ≈ 3.2 mm，无网络（`''`）。
- Ø6 mm 禁布区：`eda.pcb_MathPolygon.createPolygon(['CIRCLE',x,y,118])` → `pcb_PrimitiveRegion.create(12, poly, [5,7], name, 0, false)`；规则 `[5,7]`（禁铜/禁布）。建完必须重建铺铜，孔周才出现无铜环。
- 4 孔坐标（mil）：MH1(197,3740)、MH2(3740,3740)、MH3(1137,197)、MH4(2800,197)。
- R2 mm 圆角板框：`pcb_PrimitivePolyline`（layer=11）改 `setState_Polygon`，用 `createPolygon` 的 `[x0,y0,'L',x1,y1,...]` 折线拟合 16 段/角；R=78.740157 mil。改完重建铺铜让铜皮按圆角裁剪，并检查 Gerber `GKO`。

### 2.8 制造输出
```js
// 返回 File 对象：读 arrayBuffer 分块 btoa → 带 {name,size,type,b64} 出去（模板 scripts/export/export_manufacture.js）
const f = await eda.pcb_ManufactureData.getGerberFile('Gerber_开发板', false, 'mm'); // zip（15 条目：GTL/GBL/GTO/GBO/GTS/GBS/GTP/GKO/GDL/GDD+3×DRL+飞针JSON+下单必读）
const b = await eda.pcb_ManufactureData.getBomFile('Export_BOM','xlsx');            // xlsx（首行表头 No./Quantity/Comment/Designator/...）
const p = await eda.pcb_ManufactureData.getPickAndPlaceFile('Pick_Place','xlsx','mm'); // File.name 无扩展名 → 落盘补 .xlsx
```
- 大文件 b64 分块拼接后再 `JSON.parse`；本地 `base64.b64decode` 校验 `len==size` 再写盘（`scripts/export/decode_exports.py`）。
- 目标文件被 WPS/Excel 占用会写失败 → 写入 `<名>_最新.ext` 并告知用户。
- 核验：zip `testzip() is None`；`GTO` 字节数随丝印更新（旧包静默过期）；`GKO` 起点/圆角；`Drill_NPTH_Through.DRL` 孔数与直径；坐标表器件行数与旋转（rot90/坐标）。
- 本板实测：Gerber zip 191353 B、BOM 33 项/62 器件、PnP 62 行；btoa 带出总耗时 ~1 s/文件。

---

## 3. 最小复现 Runbook（按顺序）

```bash
# 0) 准备
export MSYS_NO_PATHCONV=1
W="<项目>/.workbuddy/tmp/schwork"; cd "$W"
# 1) 几何改摆位（例：J1/J2/J3/R25）→ 重新生成 pcb_geom2.out
python modify_geom.py            # 注意先备份 pcb_geom2.out -> pcb_geom2_v1.out
# 2) （如需）仅跑受影响网络的重布；只从 _bak 基线读
python reroute.py                # 产出 route_result_vN.json
# 3) 双校验
python validate.py route_result_vN.json
python conn_check.py route_result_vN.json
# 4) 生成推送批次
cp route_result_vN.json route_result.json && python push_gen.py
# 5) 清线（循环到 0）、逐批推送、重建铺铜、DRC/飞线回读
lceda-pro invoke --session $SID --code-file "$W/t_clear_all.js" --timeout 180000
for f in pcbjs/10_lines_*.js pcbjs/20_vias_*.js; do
  lceda-pro invoke --session $SID --code-file "$W/$f" --timeout 180000 2>/dev/null | tail -1; done
lceda-pro invoke --session $SID --code-file "$W/t_final.js" --timeout 180000
# 6) 丝印/安装孔/禁布/圆角（按需，每个脚本执行后回读 DRC）
# 7) 导出 Gerber/BOM/坐标并解码核验
```

---

## 4. 何时读哪份文档

| 你正在做的事 | 必读 |
|---|---|
| 第一次接手同类项目 / 要理解全貌 | `references/technical-manual.md` §1–§4 |
| 写 `eda.*` JS 脚本（器件/线/过孔/文本/铺铜/区域/板框） | `references/eda-api-reference.md` |
| 布线失败、DRC 报错、导出写不进去、界面不刷新 | `references/pitfalls.md` |
| 需要直接跑脚本 | `scripts/`（router/pcbgeo/validate/conn_check/push_gen/modify_geom） |
| 加丝印/修压字/算字宽与锚点/目检清单 | `references/silk-placement-guide.md` + `scripts/silk/`（shot_pcb.js / shot_now.sh / crop_calib.py / silk_build.js） |
| 电源线加粗后 DRC 爆 Clearance | `scripts/widen/adapt_widen.py` + pitfalls P-54 + API 参考 §10 |
| 导出 Gerber/BOM/坐标 | `scripts/export/export_manufacture.js` + `decode_exports.py` + API 参考 §6 |
| 看本样本的坐标、网络、命令与输出 | `cases/dual-motor-devboard/case-notes.md` |
| 规则红线（线宽/间距/DFM/审板） | 外部参考：staystrongluo-eng/lceda-layout-skill（不随本仓库分发） |

> 维护约定：每次新的板子/新的 API 实测结论，先更新 `references/pitfalls.md` 与 `eda-api-reference.md`，再同步 `SKILL.md` 的速查表。
> v1.1（2026-12-25）：新增 `silk-placement-guide.md`、`scripts/silk/`、`scripts/widen/`、`scripts/export/`；pitfalls 增补 P-51~P-58（样本② STM32F103prj1 板）。
