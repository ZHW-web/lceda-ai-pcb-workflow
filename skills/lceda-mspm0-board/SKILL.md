---
name: lceda-mspm0-board
description: 在嘉立创EDA专业版桌面客户端中，通过 lceda-pro CLI 从零完成一块 MSPM0G3507SPMR 电赛开发板的原理图、PCB、制造文件与验收闭环。速度优先版：单 session 全程、离线布线批量回写、三个验收门禁。当用户要求用嘉立创EDA专业版 CLI 从零画板、doctor 连接确认、生成 .eprj3 工程、导出 Gerber/BOM/STEP/3D图，或要求按"零 ERC/DRC、零飞线、逐脚比对网表、制造文件反查"标准交付时使用。触发词：嘉立创EDA专业版 CLI、lceda-pro、MSPM0G3507SPMR、从零画板、doctor connected、.eprj3、Gerber 反查、零飞线、逐脚比对网表。
---

# MSPM0G3507 电赛板从零交付（速度优化版 v2.0）

> 速度来源（与 v1 慢版的本质区别）：
> 1. **单 session 全程**：不做"保存→关闭→重开"循环，用等待屏障（`waitForPersistReady` / `waitForAllDocsConsistent`）代替重开验证。全流程只 open 一次、close 一次。
> 2. **离线计算、批量回写**：布线在 Python 离线 A* 完成（复用 `lceda-pcb-fullflow/scripts/`），全部校验通过后一次性批量推送（180 线/批、150 过孔/批）。禁止逐元件 API 调用。
> 3. **三个门禁替代逐步验收**：G1 原理图网表 → G2 回写后 DRC+飞线 → G3 制造文件反查。门禁之间不跑 DRC。
> 4. **API 不重复探测**：签名直接查 `../lceda-pcb-fullflow/references/eda-api-reference.md`（实测速查），只有缺的类才用 `doc api --search` 渐进查。禁止裸 `doc api` 全量 dump。

## 使用时机

用户要求：从零画 MSPM0G3507SPMR 板 / doctor 确认后交付 .eprj3 + 全套制造文件 / 按"零 ERC/DRC、零飞线、逐脚网表比对、Gerber 反查"标准验收。

**不要用于**：只改一两个元件、只做原理图、只调封装——直接对话处理，不加载本 Skill。

## 前置（两条命令，1 分钟内）

```bash
export MSYS_NO_PATHCONV=1
lceda-pro doctor
```

- 顶层 `ok:true` 且 `value.connected=true`、`value.versionMatch=true` 才继续。任一为 false：报告 `endpoint`/`bridgeVersion`/`resultChannel`，给出下一步（客户端未开？浏览器版？版本 < V4.1.70？），**停在原地不画板**。
- API 签名：先查 `../lceda-pcb-fullflow/references/eda-api-reference.md`；缺失的类用 `lceda-pro doc api --search <关键词>` → `--class-name` → `--method-name` 渐进查。**不猜签名，不裸 dump。**

## 硬约束（不变，违反即返工）

| 项 | 值 |
|---|---|
| 板框 | 45×70 mm，双层 1 oz，圆角 |
| 安装孔 | 四角 M3，孔径 Ø3.2 mm，孔心距板边 5 mm（`pcb_PrimitivePad` ELLIPSE 126mil，无网络） |
| 主控 | MSPM0G3507SPMR；**VCORE 只接 0.47 µF 对地，禁馈电/挂负载，电容紧贴器件**；VREF+ 最坏工况 ≤ VDD（REF3033 由同轨供电时确认 VDD≥3.3 V） |
| 晶振 | 40 MHz + 32.768 kHz 双晶振；晶振线**不过孔**；VCORE 走线 ≤3 mm |
| 电源 | Type-C 5V 入 + 过流/ESD；TMI3411 降压（2.5–6 V 入 / 2 A 出，电感电容按手册） |
| 外设 | CH340E（内置时钟，无需外部晶振）、SWD、W25Q128JVSIQ |
| 按键/灯 | 复位/BSL/用户三键；电源/用户双灯 |
| 排针 | 两侧各 2×20；屏幕口 1×8 硬件 SPI；**屏幕 CS ≠ Flash CS** |
| USB | 保留差分对，查回流路径与电源线宽 |
| 原理图 | 三页：电源/主控/扩展通信；正面自上而下 按键→屏幕口→主控→Flash；接口逐针标注 |

## 主流程（S0–S6，三门禁）

### S0 建工程（一次 open）

```bash
lceda-pro open --path "<目标>.eprj3"     # 拿 session id，全程复用
```

目录骨架一次建好：`成果/工程/`（.eprj3）、`成果/原理图.pdf`、`成果/看板.png`、`成果/资料/`。
**禁止直接读写 .eprj3 内部文件**（双向同步，磁盘并发改会损坏工程）。

### S1 原理图三页（Source API 批量写入 → 门禁 G1）

每页生成**一个 JS 文件、一次 invoke 写完整页**（Source API 不依赖页面渲染，是快路径）：

- **电源页**：Type-C → 过流/ESD → TMI3411 → 3.3V；REF3033；VCORE 0.47 µF；各轨去耦。
- **主控页**：MSPM0G3507SPMR、双晶振、三键、SWD、VCORE 电容、VREF 连接。
- **扩展通信页**：CH340E、W25Q128JVSIQ、1×8 SPI 屏口、两侧 2×20；屏幕 CS 与 Flash CS 是两个独立网络。

Source 写入要点（见 `../lceda-pcb-fullflow/references/eda-api-reference.md` §1）：
- 线段必须横平竖直、端点精确重合才连接；不 snap、不自动合并。
- `properties` 禁传内部键（Symbol/Device/Footprint/Unique ID）→ `PARAM_INVALID`。
- 写完每页：`sch_SourceDocument.waitForPersistReady({projectId})`（盘面新鲜）+ `sch_Document.waitForAllDocsConsistent()`（读模型新鲜）。**用屏障，不用固定 sleep，不重开 session。**

**门禁 G1**：导出原理图网表 + 逐脚"器件-引脚-网络"对照，零缺失/多连/错连；悬空脚白名单明确；位号与封装 1 脚一致。G1 不过不进 S2。

### S1.5 器件+网络进 PCB（G1 通过后立即做，实测 6.3 s 全量）

正路（ pitfalls L 节 / eda-api-reference §2A）：`dmt_EditorControl.openDocument(pcbUuid)` + `waitForDocumentReady(uuid, 60000)`（第 2 参是**位置数字**）→ 循环 `pcb_PrimitiveComponent.create({libraryUuid: 网表.projectId, uuid: props.Device}, 1, x, y, 0, false)`（器件放板外临时区，如 y=50000、x=100000+i*2000）→ `setState_Designator` → 逐 pad `toAsync().setState_Net(net)`+`done()` → `pcb_Document.save()` → 回读 `getAll()`+`getAllPins()` 逐脚 diff（判据 MISSING=0 EXTRA=0 MISMATCH=0）。模板脚本：`.workbuddy/tmp/schwork/v03_place_all.js` + `gen_v03_data.py`。

### S2 PCB 离线布线（Python 内完成，EDA 只收结果）

这是最大的提速点——**布线不在 EDA 里做**：

```bash
# 复用 lceda-pcb-fullflow/scripts（router.py / pcbgeo.py / validate.py / conn_check.py / push_gen.py）
python router.py            # 离线 A*：栅格 5 mil，过孔 23.6/11.8 mil，线宽按网络表
python validate.py route_result_v1.json    # bad width / seg-seg / seg-pad / via / edge 全 0
python conn_check.py route_result_v1.json  # split signal nets = 0（GND/+5V 平面网除外）
```

- 板框 45×70 R 圆角、四角 M3 孔、禁布区、布局（正面自上而下，结构件贴边朝外）在离线几何模型 `pcb_geom2.out` 上一次定稿；VCORE 电容贴主控、晶振贴脚、USB 差分对称短直、降压回路最小。
- **背面是可用的**：去耦/滤波电容（VCORE 0.47µF、VREF 1µF、各轨去耦）优先放主控正下方背面，pad 打短过孔连引脚（<1.5mm），比挤正面走廊更容易满足 ≤3mm 红线；晶振负载电容优先与晶振同侧，走廊挤才下背面。指示灯、排针、按键、Type-C 保持正面。
- **指示灯跟着功能走**：电源灯贴电源入口（Type-C 旁，插电即见）；用户灯贴用户键旁。串联电阻与灯同列成对布置，保持正面。
- **接口排针贴边、避拥挤**：下载/扩展排针沿板边放，周围留插杜邦线的操作空间，别塞在大排针 100mil 内侧；落点先用离线模型验证 M3 孔净距 ≥0.8mm、pad 距边 ≥0.2mm、跨网间距 ≥0.2mm。
- 离线校验**不过就在 Python 里改**，绝不把失败结果推进 EDA 试错。

### S3 批量回写 EDA → 门禁 G2

```bash
python push_gen.py                       # 生成 00_moves.js / 10_lines_*.js(180/批) / 20_vias_*.js(150/批)
lceda-pro invoke --session $SID --code-file "$W/t_clear_all.js" --timeout 180000
for f in pcbjs/10_lines_*.js pcbjs/20_vias_*.js; do
  lceda-pro invoke --session $SID --code-file "$W/$f" --timeout 180000 2>/dev/null | tail -1; done
lceda-pro invoke --session $SID --code-file "$W/t_final.js" --timeout 180000   # save→rebuild pours→DRC→飞线
```

- `--timeout` 单位是**毫秒**；JS 顶层可 await，**必须有 return**。
- 清旧线要**循环到 lines=0 且 vias=0**（单次删不干净是常态）。
- `rebuildCopperRegion` 后等 5 s 再回读（实测必要，唯一允许的固定等待）。

**门禁 G2**：`pcb_Drc.check` 返回 `drc=[]` 且 `getRatlines` 飞线为 0（零长伪飞线不算）。有 Clearance 误报先重跑铺铜重建（旧铜残留），不是真违例就不改线。G2 不过回到 S2 重布，**不得只补局部**。

### S4 网表逐脚比对（离线 diff，一次完成）

在 session 内导出原理图网表与 PCB 网表各一次，Python 逐网络逐引脚 diff，输出"器件-引脚-网络"三列对照。**不重开工程、不只依赖 DRC 的比对结果**；不一致回到 S1/S2 对应页返工后从 G1 重走。

### S5 导出 + 反查 → 门禁 G3

```js
// 一个 JS 拿全（b64 分块拼接后 JSON.parse）
const gerber = await eda.pcb_ManufactureData.getGerberFile('Gerber_MSPM0');   // zip 含钻孔/钢网/阻焊/丝印
const bom    = await eda.pcb_ManufactureData.getBomFile('BOM','xlsx');
const ppt    = await eda.pcb_ManufactureData.getPickAndPlaceFile('Coord','xlsx','mm');
```

`base64.b64decode` 后校验 `len==size` 再写盘；目标文件被占用就写 `<名>_最新.ext`。
反查用本 skill 自带脚本一次过（零依赖，已在双电机板 100×100 Gerber 上实测）：

```bash
python <skill目录>/scripts/gerber_audit.py <解压后的Gerber目录> --min-edge 0.2
# 可选: --nets pads.json（含 {x,y,net} 的焊盘网络表）→ 启用跨网间距检查
# 输出 <目录>/gerber_findings.json：四元组 ruleId/severity/evidence/suggestion + verdict
```

9 条规则：OUTLINE（板框闭合/尺寸）、LAYER-COMPLETENESS、PARSE-INTEGRITY（截断/未知结构→UNKNOWN）、
TRACE-WIDTH、DRILL-ALIGNMENT（PTH 对位铜）、DRILL-INPAD（盘中孔候选）、ANNULAR-RING、COPPER-TO-EDGE、
SOLDERMASK-SILK（阻焊覆盖+丝印压铜焊盘，自动排除过孔盖油）。
**诚实降级**：跨网间距无网络信息时判 NOT_APPLICABLE（由 G2 覆盖），不冒充 PASS；verdict=FAIL 时退出码 1。

**门禁 G3**：verdict=FAIL → 回 S3（几何问题）或 S1（网络问题）返工，**返工后从 G1 重走完整验收**；导出物全部重新导（旧文件静默过期）。

### S6 交付

`.eprj3` 入 `成果/工程/`；pdf/png 入 `成果/`；资料入 `成果/资料/`。用可见窗口打开工程并切到 PCB 页。
交付清单**逐项写明通过/未通过/未做**——CLI 查不到的项如实标"未做"（同时登记进 `成果/状态/blockers.md`），不用"看起来正常"替代。

## 状态外部化协议（防"越画越烂"，来源：12-17 STM32 板全天翻车的复盘）

长链路任务烂掉的根因不是"模型笨"，是**状态只活在上下文里 + 信错了真相源**。对策四条：

1. **状态文件放盘上，阶段入口先读**。`成果/状态/` 下四个小文件：
   - `constraints.md`——硬约束卡十条（本 SKILL"硬约束"表的原文拷贝），**每进新阶段先重读再动手**；
   - `progress.json`——阶段完成度 / 当前门禁 / 阻塞项，每阶段出口写回；
   - `checks.log`——每次 G1/G2/G3 结果**追加写**（含真实计数：DRC 条数、飞线数、diff MISSING/EXTRA/MISMATCH），禁止写"通过/正常"这种无计数结论；
   - `blockers.md`——缺口登记（缺 API、缺手册、CLI 查不到的项）。
2. **上下文只进"计数 + 差异行"，原始输出全部落盘**。网表 / DRC 报告 / Gerber 解析结果先过脚本提炼（如 `MISSING 3, EXTRA 1, MISMATCH 0` + 差异行），几千行原文不进对话。
3. **EDA 回读是唯一事实源**。本地布线模型、推送脚本的返回值、甚至 `ok:true` 都不算数——任何"完成"必须有当次 `pcb_Drc.check` / `getRatlines` / 回读计数的真实输出背书（12-17 的假进展跑了一整天的教训）。
4. **session 可断可续，不强制分段**。状态在盘上就不怕断：恢复 = 读状态文件 + EDA 回读核对，不靠上下文记忆。（不采纳"每阶段换 session"——实测重开 .eprj3 慢，等待屏障已够用。）

## 速度红线（禁止的事，违者即浪费）

1. **禁止逐元件 API 调用**——一律批量（一页一个 JS、一批 180 线）。
2. **禁止中途关闭/重开 session**——用等待屏障；全流程 open/close 各一次。
3. **禁止裸 `doc api` / `doc format` dump**（7 万字符直接爆上下文）——渐进查询。
4. **禁止固定 sleep**（唯一例外：rebuildCopperRegion 后 5 s）。
5. **禁止在 EDA 里试错布线**——校验全部在离线模型跑。
6. **禁止每个小步骤都跑 DRC**——只在 G2/G3 跑。
7. **禁止把本地计数当事实**——"完成"必须有 EDA 回读输出背书，检查结论必须带真实计数。
8. **禁止原始报告灌上下文**——网表/DRC/Gerber 先脚本提炼成"计数+差异行"再进对话。
9. 单位纪律：EDA 内部坐标 = mil，y 向上，1 mm = 39.3701 mil。

## 返工路径

| 门禁失败点 | 回到 | 之后 |
|---|---|---|
| G1 网表错 | S1 对应页 | 重走 G1→S2→G2 |
| G2 DRC/飞线 | S2 离线重布 | 重走 G2 |
| S4 网表不一致 | S1 或 S2 | 从 G1 重走全部 |
| G3 制造文件反查 | S3（几何）或 S1（网络） | 从 G1 重走全部，导出物全部重导 |
