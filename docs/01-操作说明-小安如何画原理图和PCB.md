# 操作说明：AI 是如何操作嘉立创EDA 画原理图和 PCB 的

> 口径：本文说明「AI Agent（小安 / WorkBuddy skill 体系）」操作嘉立创EDA专业版（lceda-pro）的完整方法：
> 接入方式、原理图怎么画、PCB 怎么布局、布线怎么走、回写怎么验、每一步的出门门禁是什么。
> 配套细节（API 签名、踩坑证据、参数表）全部在 `skills/lceda-pcb-fullflow/` 里，本文只给总纲和可复述的结论。
> 所有数字来自实测板卡（见 §9 与仓库 README 成绩表）。

---

## 1. 一句话结论

**AI 不靠鼠标点界面，而是用「Python 离线算 + EDA 内置 JS API 落笔 + 每次落笔回读校验」的闭环画板。**

- 通信入口：嘉立创EDA专业版自带的命令行客户端 `lceda-pro`，对正在运行的客户端执行一段 JS（`invoke`），JS 可以 `await` 所有 `eda.*` API 并 `return` 一个 JSON 结果。
- 所有几何/布线计算在 Python 侧离线完成并离线校验到 0 错，EDA 只负责「照单落笔」和最终的 DRC 背书。
- 每一步都有可复现的硬判据（退出码 / 计数 / 数组为空），不达判据不进下一阶段。

---

## 2. 接入方式：AI 怎么"连上"嘉立创

```
┌───────────────────┐   lceda-pro invoke     ┌──────────────────────┐
│  AI (agent)       │ ──────────────────────► │ 嘉立创EDA专业版客户端  │
│  python 脚本 + js │ ◄────────────────────── │ （正在运行的工程）      │
└───────────────────┘   {ok:true, value:…}   └──────────────────────┘
        │                                             │
        └── 截图/视觉核对：桌面截图 → Python 裁切放大 ──► 目检
```

调用形态（Git Bash）：

```bash
export MSYS_NO_PATHCONV=1
lceda-pro invoke --session <SESSION_ID> --code-file <绝对路径>/xxx.js --timeout 180000 2>/dev/null | tail -1
```

- `--session`：当前 EDA 窗口/会话（由 `lceda-pro` 的会话列表取得，一条会话对应一个打开的工程窗口）。
- `--timeout`：**单位是毫秒**。写成 60 会被当 60ms 截断报 `REQUEST_TIMEOUT`。
- JS 脚本顶层可以 `await`，**必须 `return`**；外层自动包装成 `{"ok":true,"value":…}`，抛异常则 `ok:false` 带 `error`。
- 批量操作（几十个器件、几百根线）用「生成器出数据 → JS 循环 → try/catch 汇总 `{ok, err}`」的批处理模式；单次 invoke 只做一类操作。
- 视觉核对：`lceda-pro activate` 激活窗口 → 桌面截图 → PIL 裁切 3× 放大逐区目检（丝印验收必须走这一步，DRC 不查丝印）。

**纪律**：不写"试错式"调用。动手前先读 API 签名（`references/eda-api-reference.md` + `skills/jlceda-pcb/references/`），任何新签名先用单件探针脚本验证并打印全部入参，通过再批量。

---

## 3. 主流程与门禁（S0 → S7）

| 阶段 | 核心动作 | 出门门禁（必须全过） |
|---|---|---|
| **S0 环境** | 找 session、确认工程里的原理图/PCB 文档 uuid、建工作目录、备份工程 | `lceda-pro invoke` 返回 `{ok:true}`；页签可读 |
| **S1 原理图** | 单页分区框 → 栅格放器件 → 直桩 wire 挂网 → 逐脚网表比对 | 逐脚 diff=0；ERC 无 error；风格/连线下发规范 |
| **S2 桥接** | 原理图器件搬进 PCB + 逐焊盘灌网络 | 器件数、位号集合、每个焊盘网络名与网表 0 差异 |
| **S3 布局** | 五步摆放 + 飞线量化评估 + 布局规则闸机 | 无重叠无出界、接口朝外、通道容量 ≥ 引脚数、飞线指标收敛 |
| **S4 布线** | 自研 A* 栅格布线器离线布线（扇出先行）、校验 | `fails=0`；几何校验五项全 0；连通性 split=0 |
| **S5 回写** | 清旧线 → 分批推送 → 铺铜重建 → DRC/飞线回读 | lines/vias 与结果一致；飞线 0；DRC `[]` |
| **S5b 加粗** | 电源线一次拉宽 → DRC 反馈逐段回缩 | Clearance 0，其他 DRC 类别空，飞线 0 |
| **S6 丝印/机械** | 引脚标注、位号归位、M3 孔+禁布区、R2 圆角板框 | 不压焊盘/不压本体/不压位号；DRC 仍 `[]`；截图目检通过 |
| **S7 导出** | Gerber/BOM/坐标表 → b64 落盘 → 解压核验 | zip 可读、层齐全、GTO 含新丝印、孔/圆角/坐标正确 |

---

## 4. 原理图（S1）怎么画

### 4.1 风格：单页功能分区框（用户指定，定版）

- **单页**装下整板（A3），**不跨页**、不用跨页连接符。
- 每个功能块画一个矩形框，框左上角标题 `序号 功能名`（如 `1 电源输入与保护`）。
- 块内：器件按 10/5 单位栅格排布，去耦电容贴芯片电源脚，关键脚旁标功能名。
- 块间：**不拉长导线**、不在导线中段贴网络标签（NetLabel）；只用**框边缘短桩 + 网络名**，同名自动成网。

### 4.2 连线方法：直桩 wire 直传 net，零 NetLabel

```js
await eda.sch_PrimitiveWire.create(segs, net)   // segs: [[x1,y1,x2,y2], …]，直接带网名
```

- 每根桩是一小段直线 wire，长度由「沿出脚方向到最近异网引脚的距离 − 5」决定，下钳位。
- 网名唯一真相源是**基准网表** `(位号, 脚号) → 网络名`，不用 EDA 自动名（`$1Nxxxx`）。
- 生成四段式：`gen_wires.py`（读引脚实测坐标 + 基准网表 → 算桩，离线消冲突）→ 产出 `s6_wires_*.js`（每批 ≤120 根）→ `lceda-pro invoke` → 回读比对。
- **引脚坐标必须实测回读**（`getAllPinsByPrimitiveId`），不许用生成时的理论坐标。
- NetLabel 被禁用：文字宽度大于脚距时会把相邻桩吸并成网（实测污染 42 根），且不贴 wire 会变悬空 `$1N`。

### 4.3 器件怎么放上去

```js
// 按 LCSC 料号查系统库器件
const r = await eda.lib_Device.searchByProperties({ supplierId: 'C25804' }, undefined, undefined, undefined, 5, 1);
// 放置 + 改位号
await eda.sch_PrimitiveComponent.create(deviceItem, x, y, rot);
```

器件参数（位号 / 料号 / x / y / 旋转 / 所属模块）全部写在一张 Python 布局表里，脚本按表生成、按表回读。

### 4.4 验证三件套（缺一不可）

| 验证 | 手段 | PASS 线 |
|---|---|---|
| 逐脚网表比对 | `sch_Netlist.getNetlist()`（返回 JSON 字符串，要二次 parse） vs 基准网表 | 284/284 全对，DIFF=0 EXTRA=0（基准 NC 脚网络为空串） |
| ERC | `sch_Drc.check(true,false,true)` | 无 error；warn 逐条可解释 |
| 目检 | `dmt_EditorControl.getCurrentRenderedAreaImage()` 整页截图 + PIL 裁切 | 网名齐全、无灰桩、无压框 |

> 实测速度（47 器件 / 279 桩）：布局 24s，桩生成 2s 离线，推送 3 批共 6.7s，ERC+比对 10s，**合计约 45 秒**（前提：布局表与基准网表已定）。

### 4.5 手改器件后的修复 SOP

`wire` 不跟随器件移动 —— 谁手动挪了器件，桩必脱开串网。流程固定：回读引脚新坐标 → 圈区域删旧桩 → 移位 → 按 `(脚号→net)` **按脚号配对**逐脚重建 → 三件套验证。

---

## 5. 桥接（S2）：原理图 → PCB

**实测唯一正路**：利用**工程现成的 PCB 文档**，用系统库引用逐个 `pcb_PrimitiveComponent.create`，再逐焊盘 `setState_Net` 灌网。

1. 激活 PCB 文档：`activateDocument('pcbUuid@projectUuid')`；画布 API 前置 `openDocument(uuid)` + `waitForDocumentReady(uuid, 60000)`（第二参叫 `timeoutMs`）。
2. 放器件（**libraryUuid 必须是 `getSystemLibraryUuid()` 或网表的 projectId，不是裸 uuid**）：
   ```js
   await eda.pcb_PrimitiveComponent.create({ libraryUuid, uuid: deviceUuid }, 1, x, y, rot, false);
   ```
   其中 `deviceUuid` 来自 `lib_Device.searchByProperties({supplierId:'C25804'},…)`，或同工程原理图网表的 `components[gge].props.Device`。
3. `setState_Designator` 改位号（库默认位号会撞，如 F1 出来叫 U1）。
4. 逐焊盘灌网：`p.toAsync().setState_Net('+3V3')` + `await done()`（空串清网络；NC 脚不灌）。
5. 回读逐脚 diff = 0 → `save`。

坑：`createBoard` 不会生成 PCB 文档；工程库路线 `{libraryUuid: projectId}` 实测失败；`importChanges` 走弹窗需人工点"应用修改"，返回 true 不代表生效（P-55）。

实测：47 器件 / 279 网络 31 秒完成，回读 0 差异。

---

## 6. PCB 布局（S3）怎么摆

### 6.1 摆放顺序五步法

1. **机械定死件先摆**：板边接口（Type-C/排针/接线端子/屏口）、按键、安装孔周边。接口**贴边、开口朝板外**，摆完先停确认方向。
2. **核心器件定骨架**：MCU/电源芯片居中偏信号流向（输入左/上 → 处理中 → 输出右/下）。
3. **功能分区**：电源 / 主控 / 驱动 / 接口成区；数模、强弱信号分离。
4. **小件最后**：去耦电容 ≤3mm 贴电源脚、同层不过孔；去耦/上拉**不许堵在芯片出线多的一侧**。
5. **先大后小、先难后易**。

### 6.2 量化飞线评估（防"凭感觉摆"）

- 布局阶段先用网表算飞线（MST）：**飞线总长、交叉数、交叉最多的器件和网络、最密格子**。
- 逐项优化（转向/转 90°/180°/换位/对调等价引脚/挪挡出线口的小件），**每改一处重算指标，降了才保留，升了就撤销**。
- 停机判据：连续 2 次微调不再明显下降。指标写进检查日志。

### 6.3 量化规则（硬闸机）

| 项 | 判据 |
|---|---|
| 器件重叠 / 出界 | 0 |
| 接口朝外 | 全部连接器开口朝板外、不挡拆 |
| 晶振 | 距脚 1~3mm、同层、下方禁走线禁铺铜 |
| 去耦电容 | ≤3mm 贴电源脚，不堵走廊 |
| 密脚器件出线通道 | 四边逃逸通道容量 ≥ 引脚数（不够就回布局） |
| 板边器件 | 距板边 ≥2 倍板厚 |
| 太挤时 | 不硬挤：放底面 / 芯片放底面 / 扩框，三选一带代价请示 |

### 6.4 几何快照

PCB 上摆完后用一段 JS 把每个器件的中心/旋转/每个焊盘坐标与网络导出成 `pcb_geom.out`，**这是后续 Python 侧唯一事实来源**；之后任何挪动都改这份几何快照并同步回写到 EDA。

---

## 7. 布线（S4 → S5）：Python 算线，EDA 落笔

### 7.1 自研 A* 栅格布线器（`scripts/router.py` + `scripts/pcbgeo.py`）

| 参数 | 值（双层板样本） | 说明 |
|---|---|---|
| 栅格 | 5 mil，node = `j*NX+i` | 板越小栅格越细 |
| 板边距 | 12 mil | ≈0.3 mm |
| 间距余量 | 6.4 mil | 覆盖 0.152 mm 规则 |
| 过孔 | 外径 23.6 / 钻孔 11.8 mil | |
| 层 | 顶层 1、底层 2、通孔 12（可换层） | SMD 焊盘只在对应层 |
| 代价 | 过孔 55，转向 (0,3,8) | 抑制换层与锯齿 |
| 平面网络 | GND / 电源走铺铜 | 不参与信号连通判定 |

**顺序强制"扇出先行"**：① 密脚器件（LQFP/细间距）先 escape 出脚到器件外缘 → ② 晶振/电源短网 → ③ 长网（禁止穿越扇出保留带）。布线顺序按拥挤度预估，失败先拆线诊断再重布；**连续 2 轮无净进展强制停，回布局，不许调参数硬撑**。

### 7.2 离线双校验（全 0 才允许推送）

```bash
python validate.py  route_result_vN.json   # 线宽违规 / 线-线 / 线-焊盘 / 过孔 / 板边 = 0
python conn_check.py route_result_vN.json  # split signal nets = 0（平面网络除外）
```

### 7.3 回写 EDA（硬顺序）

1. `t_clear_all.js` 清空全部 `pcb_PrimitiveLine`/`pcb_PrimitiveVia`，**循环到 0**（单次 delete 删不干净）。
2. `push_gen.py` 把结果切成批次：`00_moves.js`、`10_lines_*.js`（180/批）、`20_vias_*.js`（150/批）。
3. 逐批 `invoke`，核对 `ok` 数无 `err`。
4. `t_final.js`：`save` → 全部铺铜 `rebuildCopperRegion` → 等 5~6s → `save` → 统计 + `pcb_Drc.check(false,false,true)` + `getRatlines`。
5. 判据：飞线 0（长度≈0 的零长伪飞线不算）、DRC `[]`。

关键 API：

```js
await eda.pcb_PrimitiveLine.create(net, layerNum, x1, y1, x2, y2, width, false); // layerNum 1/2
await eda.pcb_PrimitiveVia.create(net, x, y, 11.8, 23.6, 0, null, null, false);   // 钻孔, 外径
```

> 坑：过孔缺参 → 不并网 → 0 长飞线 + Connection Error；铺铜矩形 `['R', x, y, w, h, 0, 0]` 的 x,y 是**上边起点向 −y 延伸**。

---

## 8. 收尾：加粗 / 丝印 / 机械 / 导出

### 8.1 电源线自适应加粗（DRC 反馈回缩）

一次拉到目标宽度（如 5V 40mil / 3V3 30mil）→ 会爆上百条 Clearance Error → 循环：重建铺铜 → DRC → 对每条 Clearance 按 `delta = 2*(shouldBe − minDistance) + 0.5` 回缩目标网络线段 → 再跑，4 轮收敛到 Clearance 0。

### 8.2 丝印标注与避让

- 三条铁律：① 只认真实丝印（footprint 本体图形 API 遍历不到，画布斜体网络名是叠加层，不进 Gerber）；② 丝印不参与 DRC，验收只能**截图 + 3× 放大逐区目检**；③ 全部标注只存在**一张 C 表** `[[text, fs, x, y, align], …]`，脚本"先删全部 String 再全建"（幂等，34 条约 1.9s）。
- 字体与锚点：ASCII 字宽 ≈0.6~0.69×fs，CJK ≈1.0×fs，墨迹高 ≈0.85×fs；对齐模式决定锚点是左下/中心/右下。
- 流程：核对 `allPads[ref][i].net` → 按优先级选带（焊盘外侧 → 邻框间空带 → 本体框内侧 → 缩字号 → 换侧）→ 截图像素切片扫黄色 runs 量边界 → 写表重建 → 裁切目检 → 补跑 DRC。

### 8.3 机械

- M3 非金属化安装孔：`pcb_PrimitivePad.create(12, 'MH1', x, y, 0, ['ELLIPSE',126,126], '', ['ROUND',126], …)`，孔径 126mil≈3.2mm，无网络。
- Ø6mm 禁布区：`pcb_MathPolygon.createPolygon(['CIRCLE',x,y,118])` → `pcb_PrimitiveRegion.create(12, poly, [5,7], name, 0, false)`；建完必须重建铺铜才出现无铜环。
- R2mm 圆角板框：改 layer 11 的 `Polyline` 多边形，每角 16 段折线拟合；改完重建铺铜并按 Gerber `GKO` 核验。
- 封装里的**隐藏孔**（layer12 SOLID CIRCLE）不在 pads 列表里 → 用虚拟障碍补 DRC 的 Slot Region 误报（P-59）。

### 8.4 导出核验（S7）

```js
const f = await eda.pcb_ManufactureData.getGerberFile('Gerber_xxx', false, 'mm');  // zip
const b = await eda.pcb_ManufactureData.getBomFile('Export_BOM', 'xlsx');
const p = await eda.pcb_ManufactureData.getPickAndPlaceFile('Pick_Place', 'xlsx', 'mm');
```

返回 File 对象 → 读 `arrayBuffer` 分块 `btoa` 带出 → 本地 `base64.b64decode` 校验 `len==size` 落盘（PnP 返回名无扩展名，要补 `.xlsx`）。
核验：`zip.testzip() is None`；层齐全；`GTO` 字节数随丝印更新（旧包会静默过期）；`GKO` 起点/圆角；NPTH 钻孔数与直径；坐标表是新摆位。

---

## 9. 实测成绩（按时间顺序）

| 板 | 规格 | 规模 | 布线终态 | 备注 |
|---|---|---|---|---|
| 双电机驱动/开发板 | 4 层 100×100 | 114 器件 | 1371 线 / 270 孔 / 4 铺铜 / DRC 0 | 全流程首块；含 M3 孔、R2 圆角 |
| STM32F103prj1 | 双层 80×60 | 62 器件 | 475 线 / 20 孔 / 2 铺铜 / DRC `[]` | 34 条丝印 3 轮避让；电源加粗 4 轮收敛 |
| 粮仓 STM32F407 拓展板 | 双层 100×100 | 38 器件 / 209 焊盘 全 THT | 324 线 / 35 孔 / 2 铺铜 / 飞线 0 / DRC `[]` | 排母距 35.56mm 由源文件实测 |
| 视觉障碍板 | 双层 80×100 | 18 器件 / 114 焊盘 + 4 M3 | 141 线 / 5 孔 / 2 铺铜 / DRC `[]` | 直接建器件须补 UniqueId+Channel ID 对齐 |
| 智能门锁板 | 双层 100×100 | 28 器件 / 136 焊盘 | 242 线 / 19 孔 / 2 铺铜 / 飞线 0 / DRC `[]` | 隐藏孔坑（P-59）在此发现 |
| MSPM0G3507 电赛板 | 双层 45×70 | 47 器件 / 284 焊盘 | S1 逐脚 284/284、S3 布局完成；**S4 失败 45 网** | 根因：布局堵走廊 + 先走网封出脚口；复盘在 `reviews/布线布局复盘/` |

---

## 10. 贯穿全程的纪律（为什么能稳定复现）

1. **先停后做**：需求有歧义（孔位、朝向、脚序）先摆选项让用户拍板，不猜。
2. **一切结论靠回读**：任何"好了/0 错"必须贴真实返回；不靠口头。
3. **备份基线再动手**：重布前另存结果；重布只从备份基线读，不在上次输出上叠加。
4. **单步可定位**：一次只改一类（几何 → 重布 → 铺铜 → 丝印 → 机械 → 导出），每步 save 并回读计数。
5. **导出前必须重读状态**：任何改动后 Gerber/BOM/坐标都要重导并核验。
6. **单位纪律**：EDA 内部坐标 mil，y 向上，1mm = 39.3701mil；`zoomTo` 的 x,y 是数据坐标×100。
7. **长上下文防腐**：每轮先读状态文件（progress / checks.log 末尾），不靠会话记忆；手算/对照先脚本打印当前实际值。
8. **布线失败先查布局**：连续 2 轮失败网数不降 → 强制停，回布局；不调参数硬撑。
9. **视觉证据三问**：截图是操作前还是后（核对 mtime）？画布上哪些是真丝印哪些是叠加层？结论能否用像素切片复现？

---

## 11. 仓库内文件对照

| 主题 | 文件 |
|---|---|
| 全流程总纲、门禁 | `skills/lceda-pcb-fullflow/SKILL.md` |
| 完整技术手册（数据流/参数/样例） | `skills/lceda-pcb-fullflow/references/technical-manual.md` |
| EDA JS API 实测签名 | `skills/lceda-pcb-fullflow/references/eda-api-reference.md` |
| 踩坑真相源 P-01~P-59 | `skills/lceda-pcb-fullflow/references/pitfalls.md` |
| 原理图风格 | `skills/lceda-pcb-fullflow/references/schematic-style.md` |
| 原理图连线 SOP | `skills/lceda-pcb-fullflow/references/s1-wiring-playbook.md` |
| 摆放方法论 | `skills/lceda-pcb-fullflow/references/placement-guide.md` |
| 布局布线量化规则 | `skills/lceda-pcb-fullflow/references/layout-routing-guide.md` |
| 丝印避让专册 | `skills/lceda-pcb-fullflow/references/silk-placement-guide.md` |
| 脚本（布线器/校验/推送/加粗/丝印/导出） | `skills/lceda-pcb-fullflow/scripts/` |
| 规则红线库（外部参考，不随本仓库分发） | [staystrongluo-eng/lceda-layout-skill](https://github.com/staystrongluo-eng/lceda-layout-skill) |
| 完整 API 参考（127 类） | `skills/jlceda-pcb/` |
| 复盘报告（HTML） | `docs/reviews/` |
