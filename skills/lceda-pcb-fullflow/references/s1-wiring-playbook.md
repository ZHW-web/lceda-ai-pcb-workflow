# S1 原理图连线标准作业书（直桩方案 v7 定版）

> 2026-12-19 定版，来源：MSPM0 电赛板 v2 工程实战（279 根直桩、逐脚 284 全对、排针修复实战）。
> **周工拍板：后续原理图连线一律按本作业书执行，不再试其他方案。**
> 视觉风格规范见 `schematic-style.md`；逐条坑的完整证据见 `pitfalls.md`（P-48 等）。

---

## 0. 一句话结论

**连线 = 短直桩 wire + `SCH_PrimitiveWire.create(segs, net)` 直传网名。零 NetLabel、零跨页标签、零长导线。**
网名显示由编辑器自动渲染在 wire 中点；同 net 的 wire 靠同名自动归并成网。

---

## 1. 生成器模式（禁止手写 JS）

py 生成 → js 批次 → invoke 推送 → 回读验证，四段式：

```
gen_wires.py        # 读 pins 回读基线 + 基准网表，算出每根桩 (net, [x1,y1,x2,y2])
  ↓ 产出 s6_wires_00..NN.js（每批 ≤120 根）
lceda-pro invoke    # 逐批执行 create
g1_compare.py       # 逐脚比对 + ERC
```

- 输入三源（缺一不可）：
  1. **引脚实测坐标**：`sch_PrimitiveComponent.getAllPinsByPrimitiveId` 回读落盘（`pins_vN.json`），**不许用生成时的理论坐标**；
  2. **基准网表** `netlist_jlc.txt`：`(designator, pinNo) -> net`，是网名唯一真相源；
  3. 图幅边界 `BND = (35, 35, 1620, 1135)`（A3 1655×1170 留边 35）。

- 桩长规则（v7）：
  - 默认 12（10mil 单位，即 120mil）；上排有空间可用 18；
  - `ray_clearance`：桩长上限 = 沿出脚方向最近**异网**引脚距离 − 5，同排交错防相邻桩打架；
  - 密集引脚列（间距 10）桩长 ≥6 即永不接触；
  - 终点出 BND 则钳位（L → 2L/3 → L/2 → 4 逐级收缩）。

---

## 2. 排针/多脚器件修复 SOP（P-48 实战套路）

触发条件：**任何人手动/脚本移动过器件**（wire 不跟随引脚，必脱开）。

1. **探针**：`getAllPinsByPrimitiveId` 拿该器件全部引脚现坐标；
2. **region 删桩**：`sch_Document.getElementsInRegion` 圈定该器件引脚区（region 边界要避开邻器件桩位，先侦察邻件坐标），收集 `type==='Wire'` 的 primitiveId → `sch_PrimitiveWire.delete(ids)`；
3. **移位**：`setState_X/Y + done()`；
4. **逐脚重建**：按基准网表 `(引脚号→net)` 逐脚 create，**按引脚号配对，禁止按排序索引配对**（J4 错 6 位的教训）；
5. **验证三件套**（见 §4）。

参考实现：`板卡/MSPM0电赛板/work/q3_fix_j4.js`（删 40 → 移位 → 重建 40，一次跑完）。

---

## 3. 生成器内部必做的自检（省 2 小时返工）

1. **冲突消解用精确几何**，eps=1.0：端点重合 / T 型落点 / 共线重叠 / 正交交叉四类判定。
   ⚠️ eps 放宽到 3 会把合法近距当冲突 → 永远修不完（v5 死循环教训）。
2. **每轮全量重扫冲突**（几十秒可接受），禁增量互锁（会卡死）。
3. 生成完先本地统计：桩数 vs 基准非 NC 脚数必须相等，再推送。

---

## 4. 验证三件套（出门禁，缺一不可）

| 验证 | API | PASS 线 |
|---|---|---|
| ERC | `sch_Drc.check(true,false,true)` | 无 error；warn 逐条确认可解释 |
| 逐脚比对 | `sch_Netlist.getNetlist()`（返回 JSON 字符串需二次 parse）vs 基准 `netlist_jlc.txt` | 284/284，DIFF=0 EXTRA=0（基准 NC 脚 net 是**空串**，过滤 `ref[k]` 非空，别只滤 `__NC__`） |
| 目检 | `dmt_EditorControl.getCurrentRenderedAreaImage()` 整页截图 + PIL 裁剪放大 | 网名齐全无灰桩、无压框切字 |

`sch_PrimitiveWire.getAll()` 在原理图**恒返回 0**（不可用）；查 wire 一律走 region 查询，三定位参数缺一不可：
`{projectId, schematicName, pageName, region:{minX,minY,maxX,maxY}}`。

---

## 5. 坑速查（详证据见 pitfalls.md）

| 坑 | 一句话铁律 |
|---|---|
| NetLabel 吸附污染 | 文字宽 ~30 > 脚距 10 时把邻桩吸并（+3V3 污染 42 根）；**禁用** |
| label 不贴 wire | 变悬空 `$1N`，ERC 报 SHOWDANDLING |
| 直连长导线 | 横穿器件符号 → 多脚并网；只用短桩 |
| 阶梯/弯折桩 | 竖排同向弯折腿共线重叠，结构性死结；**放弃弯折** |
| wire 不跟随移动 | 手动移器件必脱开 → 走 §2 SOP（P-48） |
| 页外元素 | region 查不到、`delete` 返回 true 是**假成功**；ERC OBJECTOUTSIDESHEET 即页外垃圾 |
| 改图幅 | `modifySchematicPageTitleBlock` 用 **`'Size'`** 键（`'Page Size'` 无效） |
| region 查询 | 三定位参数缺一返回空；`getAll()` 原理图恒 0 |

---

## 6. 迭代成本纪律（为什么之前慢）

- 每轮"生成→推送→ERC"全量验证约 3~5 分钟，方案试错 3 轮 ≈ 1.5 小时蒸发。
- **先离线仿真再推送**：冲突消解、钳位、桩长全部在 py 里算完，js 只做无脑 create——推送次数压到 1 次。
- 方案试错上限 2 轮：第 2 轮还不收敛就停下来写对比表让周工拍板（纪律第 1 条），不开第 3 轮。

---

## 7. 实测速度基线（2026-12-19 P2 复刻实测，流程定版后）

| 步骤 | 耗时 | 说明 |
|---|---|---|
| 建页 + A3 图幅 | ~1 s | `createSchematicPage(schUuid,'P2')` + `modifySchematicPageTitleBlock(true,{'Size':{showTitle:false,showValue:false,value:'A3'}})` |
| 布局（12 框 + 47 器件 + 284 脚回读） | 24 s | 含 LCSC 库检索（29 个料号） |
| 连线生成（py 离线） | ~2 s | 279 组，冲突 2 轮清零 |
| 连线推送（3 批 invoke） | 6.7 s | 120+120+39，零错误 |
| ERC + 逐脚比对 | ~10 s | 279/279 全对 |

**合计纯流程 ≈ 45 秒**（对比定版前试错一下午）。前提：布局表/基准网表/桩长规则已定（复刻或微调场景）。

### 8. 新坑：同工程新建页，位号自动递增
- 现象：新页 `create` 器件后 `setState_Designator('C12')` 不生效/被改——EDA 按工程内已有位号自动分配（C12→C28、R6→R16、SW1→SW4）。
- 影响：**网名连接完全不受影响**（wire 直传 net 与位号无关），逐脚比对需按坐标映射回基准位号（回读组件 x,y → 对照布局表）。
- 铁律：多页工程里验证网表不能直接按位号配对，先回读实际位号；若需要固定位号，必须让工程里不存在的位号或单页工程。
