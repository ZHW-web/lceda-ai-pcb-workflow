---
name: jlceda-pcb
description: 嘉立创EDA专业版（EasyEDA Pro）PCB 设计技能。让 AI 直接操作正在运行的嘉立创EDA 客户端：画板、改板、布局、布线、铺铜、跑 DRC、导出 Gerber/BOM/坐标/STEP、下单打样；也覆盖原理图、封装、器件库与工程源文件格式，并附 127 个类的完整 API 参考和桥接服务。触发场景：用户提到嘉立创EDA、立创EDA、EasyEDA、专业版、画 PCB、画板、布线、走线、铺铜、泪滴、DRC、Gerber、BOM、打板、打样、下单、原理图、封装、器件库、PCB 源文件格式，或说「嘉立创EDA，启动！」「立创EDA，启动！」「EDA，启动！」；也用于嘉立创EDA 扩展（.eext）开发时的 API 查询与联调。注意：嘉立创EDA 的英文名是 EasyEDA，二者是同一个产品。
license: MIT
compatibility: 需要 Node.js 20.17.0+（写 .eext 扩展的硬性下限，见 guide/），以及装了扩展支持的嘉立创EDA专业版桌面客户端
metadata:
  author: 小安（派生自 JLCEDA 官方 easyeda-api v1.1.36）
  upstream: https://github.com/easyeda/easyeda-api-skill
  upstream_version: "1.1.36"
  scope: 画 PCB 主线（中文）
agent_created: true
---

# 嘉立创EDA 专业版 · PCB 设计技能

用 AI 直接操作**正在运行的嘉立创EDA专业版客户端**：画板、改板、布局布线、跑 DRC、导出制造文件。

链路是这样的：

```
┌──────────┐  HTTP/WS   ┌────────────────┐  WebSocket  ┌───────────────┐
│ AI Agent │ ◄────────► │ 桥接服务(Node)  │ ◄─────────► │ 嘉立创EDA客户端 │
│ (本技能)  │  49620-29  │ bridge-server  │  49620-29   │ run-api-gateway│
└──────────┘            └────────────────┘             └───────────────┘
```

**桥接服务是唯一通道。** 没有它，AI 只能"盲写"代码，无法验证、无法读回结果。所以任何 EDA 操作前，先确认桥在跑、EDA 已连上。

## 技能根目录

本技能根目录（下文记为 `$SKILL_DIR`）：

```
<你的技能目录>/skills/jlceda-pcb   （本文以环境变量 $SKILL_DIR 代指）
```

**注意**：WorkBuddy 不会注入 `CLAUDE_SKILL_DIR` 环境变量。凡克隆自上游文档、写作 `${CLAUDE_SKILL_DIR}` 的地方，一律用上面的绝对路径替换（技能若被移动，以实际所在目录为准）。

## 三条硬规则（违反必出错）

### 规则 1：调用前必须读签名

`references/` 里躺着一份自动生成的完整 API 参考。**任何 API 调用之前，先读它的签名** —— 参数类型、返回类型、"备注"。

三个最高频的翻车点：

1. **漏 `await`** —— 几乎所有方法返回 `Promise<T>`。看签名里有没有 `Promise<...>`，有就必须 `await`，否则拿到的是一个 pending 的 Promise 对象。
2. **用裸数字当枚举** —— 层号、焊盘类型、对齐方式等参数必须用枚举成员，如 `EPCB_LayerId.TOP` 而不是 `1`。**禁止猜数值。**
3. **假设参数类型** —— `create()` 和 `modify()` 的参数顺序/类型常常不同，别照着 create 写 modify。单位也各不相同。

### 规则 2：先验文档状态

**PCB 类 API 要求当前激活的是 PCB 文档；SCH 类 API 要求激活的是原理图页。** 文档不对，返回 `null` 或报错。

每次进 EDA 操作前先跑这段：

```javascript
const project = await eda.dmt_Project.getCurrentProjectInfo();
if (!project) {
  return "错误：当前没有打开任何工程。若刚用 createProject 新建，必须先 openProject 打开，否则无法操作文档。";
}
const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (doc?.documentType !== EDMT_EditorDocumentType.PCB) {
  return "错误：当前激活文档不是 PCB。请先打开 PCB 文档。";
}
```

**三个实测坑**：

- 新建工程后**必须先 `openProject()` 打开**才能操作里面的文档，否则所有 PCB/SCH 操作返回 `null`。
- **停在起始页时**，`getCurrentDocumentInfo()` 返回 `{ documentType: -1, uuid: "tab_page1", tabId: "tab_page1" }`。`-1` 是 `EDMT_EditorDocumentType.HOME`（起始页），**不是错误**，是"还没打开工程"的信号。此时 `dmt_Project.getCurrentProjectInfo()` 返回 `null`。
- 同在起始页状态下，`dmt_Team.getAllInvolvedTeamInfo()` 会抛 `TypeError: Cannot read properties of undefined (reading 'children')`。**这不是 API 不存在**，是当前没有可枚举上下文。先让用户打开工程再用。

### 规则 3：坐标系不同单位

| 域 | 单位 | 换算 |
|---|---|---|
| **PCB** | 1 mil | 1 mm ≈ 39.37 |
| **原理图** | 0.01 inch（= 10 mil） | 1 mm ≈ 3.937 |

**这是 AI 最容易犯的错，错一个量级（10×）。** 原理图里想要 0.5 inch = 500 mil，要写 `50`，不是 `500`。

需要换算时用 API，别心算：`await eda.sys_Unit.mmToMil(1, 3)` / `mmToInch` / `inchToMil` …

## 首次启动

### 1. 装依赖（只做一次）

```bash
cd "$SKILL_DIR" && npm install
```

### 2. 后台启动桥接服务

> **必须后台运行**，前台跑会阻塞住 AI。

```bash
# 先探测是否已在跑
BRIDGE_PORT=""
for port in $(seq 49620 49629); do
  if curl -s "http://127.0.0.1:$port/health" 2>/dev/null | grep -q '"easyeda-bridge"'; then
    BRIDGE_PORT=$port; echo "桥已在端口 $port 运行"; break
  fi
done

# 没跑就起一个
if [ -z "$BRIDGE_PORT" ]; then
  node "$SKILL_DIR/scripts/bridge-server.mjs" &
  sleep 2
  for port in $(seq 49620 49629); do
    if curl -s "http://127.0.0.1:$port/health" 2>/dev/null | grep -q '"easyeda-bridge"'; then
      BRIDGE_PORT=$port; break
    fi
  done
fi
echo "BRIDGE_PORT=${BRIDGE_PORT:-未启动}"
```

### 3. EDA 侧准备（GUI，AI 替不了，必须让用户做）

让用户装 `run-api-gateway` 扩展：

- 商店：https://jlc-ext.com/item/oshwhub/run-api-gateway
- 或者 https://ext.lceda.cn/item/oshwhub/run-api-gateway

装完后在**扩展管理器**里勾上 **允许外部交互** 和 **在顶栏显示**。看到顶栏出现 **API Gateway** 菜单（含"重新连接""停止连接""切换自动连接状态""关于…"）就算加载成功。

连接不上时的排查顺序：`API Gateway → 重新连接` → 确认 EDA 进程在跑 → 确认本技能与桥可用。

### 4. 确认连接 + 选窗口

```bash
curl "http://127.0.0.1:$BRIDGE_PORT/health"        # edaConnected 应为 true
curl "http://127.0.0.1:$BRIDGE_PORT/eda-windows"   # 列出所有已连窗口
```

按窗口数量处理：

| 窗口数 | 动作 |
|---|---|
| 0 | 告诉用户扩展没装好或没加载，给下载链接 |
| 1 | 自动选中，告知"✅ 已连接，活动窗口 xxx，可以开工" |
| ≥2 | 列出窗口让用户选 |

选窗口：

```bash
curl -X POST "http://127.0.0.1:$BRIDGE_PORT/eda-windows/select" \
  -H "Content-Type: application/json" -d '{"windowId":"abc-123"}'
```

**多窗口不必每次检查** —— 只在首次操作、或收到 EDA 断开错误时才处理。

### 5. 触发语

用户说 **"嘉立创EDA，启动！"** / **"立创EDA，启动！"** / **"EDA，启动！"** 时：

**先原样回一行 `📋 EasyEDA Session` 作为会话标题**，然后再往下走启动流程。

## 执行代码

代码通过 `POST /execute` 送进 EDA：

```bash
curl -X POST "http://127.0.0.1:$BRIDGE_PORT/execute" \
  -H "Content-Type: application/json" \
  -d '{"code":"return await eda.dmt_Project.getCurrentProjectInfo();"}'
```

代码在 EDA 的**浏览器运行时**里以这个形式执行：

```javascript
async function(eda) {
  // 用 eda 全局对象访问所有模块，例如 eda.pcb_PrimitiveLine
  // 必须用 return 把结果送回来
  // 不要写注释（代码通常被拼成单行发送）
}
```

**硬约束：**

- **必须 `return`** —— `console.log` 的输出**抓不到**。
- 所有返回 Promise 的方法都要 `await`。
- **不要写注释**，代码是单行传输。
- 没有 Node.js API（`fs`、`path` 等），没有 `window` / `document` / `alert` / `confirm` / `localStorage`（主进程里）。
- 用户可见提示用 `eda.sys_Message.showToastMessage(msg)`。
- 用到枚举时**用成员名，不要用数值**。

### 修改图元用 async 模式

`create` 直接调，改已有图元推荐异步写法：

```javascript
const prim = await eda.pcb_PrimitiveVia.get([viaId]);
const ap = prim.toAsync();
ap.setState_X(newX);
ap.setState_Y(newY);
ap.setState_Diameter(diameter);
ap.done();
```

也有同步的 `modify(primitiveId, property)` 形式，签名见 `references/classes/`。

## 标准画板流程

按这个顺序推进，每步做完把结果读回来验证：

| 步骤 | 干什么 | 主力 API |
|---|---|---|
| 1 | 开工程、建/开 PCB、确认文档状态 | `dmt_Project.*`、`dmt_Pcb.*`、`dmt_SelectControl.getCurrentDocumentInfo()` |
| 2 | 设层数与板型 | `pcb_Layer.setTheNumberOfCopperLayers(2\|4\|...)`、`setPcbType()` |
| 3 | 画板框（BOARD_OUTLINE 层） | `pcb_PrimitiveLine.create(...)`、`pcb_PrimitivePolyline.create(...)`；圆弧用 `pcb_PrimitiveArc` |
| 4 | 放器件 | `pcb_PrimitiveComponent.create(component, layer, x, y, rotation, primitiveLock)` 或 `placeComponentWithMouse()` |
| 5 | 布线 | `pcb_PrimitiveLine.create(net, layer, x1,y1,x2,y2, width)`；换层用 `pcb_PrimitiveVia.create(...)` |
| 6 | 铺铜 | `pcb_PrimitivePour.create(net, layer, polygon, ...)` 画铜边框，`pcb_PrimitivePoured` 读回填充结果 |
| 7 | 检查 | `pcb_Drc.check(strict, userInterface, verbose)`；网长、飞线、选中用 `pcb_Net.*`、`pcb_SelectControl.*` |
| 8 | 出制造文件 | `pcb_ManufactureData.getGerberFile()` / `getBomFile()` / `getPickAndPlaceFile()` / `get3DFile()` |
| 9 | 下单打样 | `pcb_ManufactureData.placePcbOrder()`（PCB）、`placeSmtComponentsOrder()`（SMT）、`placeComponentsOrder()`（器件） |

**器件与板框要先在原理图里连好**，PCB 上的网络（net 字符串）来自原理图的网络标签。纯手搓 PCB 也能做，但 net 要自己写对。

### 板框的坑：必须用 `pcb_MathPolygon` 先构造多边形

`pcb_PrimitivePolyline.create(net, layer, polygon, lineWidth, lock)` **不能直接传点数组**，
会报"无法创建多边形图元"（试过 7 种格式 A~G 全部失败）。正确姿势：

```js
const poly = await eda.pcb_MathPolygon.createPolygon(["R", x, y, w, h, rot, round]);
await eda.pcb_PrimitivePolyline.create("", 11, poly, 5, false);   // layer 11 = BOARD_OUTLINE
```

矩形板框示例（40×80mm）：`["R", 0, 0, 1574.8, 3149.61, 0, 0]` —— 单位是 **mil**，
1mm = 39.3700787401575mil。

### `importChanges()` 在本扩展版本是空操作

`pcb_Document.importChanges()` 返回 `true` 但 PCB **零变更**（反复验证过 4 次）。
原理图 → PCB 的同步**只能让用户在 EDA 界面上手动点"导入变更"**，API 替不了。

另外 `pcb_Document.autoRouting` **不存在**（`is not a function`，文档比实装新），
`eda` 顶层 94 个对象里没有任何自动布线入口。真要自动布线得自己写。

## PCB 布局与布线实务（踩坑沉淀）

### 铁律一：封装引脚方位必须实测，不能凭直觉

LQFP/QFP 类的 pin1 起始位置和绕行方向**随封装库而异**。实测 STM32F103C8T6（LQFP-48）
在嘉立创默认 footprint 下：

| 引脚号 | 所在边 | 排列 |
|---|---|---|
| 1-12 | **下边** | 左 → 右（pin1 在左下） |
| 13-24 | **右边** | 上 → 下 |
| 25-36 | **上边** | 右 → 左 |
| 37-48 | **左边** | 下 → 上 |

即**逆时针绕行、起点在下边偏右** —— 和"pin1 在左上、顺时针"的常见直觉正好差 90°+。

> **量一次 `edapcb_PrimitiveComponent.getAllPinsByPrimitiveId(id)` 只要 10 秒；
> 猜错要赔一整天。** 布局前先打印每个 pin 的 `x/y` 并按 x=中心 分四边，
> 这是所有后续决策的地基。

### 铁律二：排针/接口的网络映射必须按"最近边"分配

一块板上若有两个排针 H1（左）、H2（右），**不要把 MCU 的引脚按功能或编号顺序随便分**。
正确做法：

1. 算出 MCU 芯片中心 `(cx, cy)`；
2. 每个信号引脚按所在边归属：左边 → H1，右边 → H2，上/下边 → 按 `x` 相对 `cx` 分左右；
3. **校验单调性**：分配到 H1 的网络，按 H1 引脚号升序时其 MCU 引脚 y 必须单调递增
   （H2 同理）。不单调就意味着走线要交叉。

```python
ys = [h1_pin_y(n) for n in sorted(H1_SIGNAL_NETS)]   # 按 H1 引脚号排序
assert all(ys[i] <= ys[i+1] for i in range(len(ys)-1)), "引脚映射有交叉，需重排"
```

实测：映射改对后未通点对 36 → 34（单独），叠加布局微调 → 30。
**映射错误是最贵的一类错误**——它会让 20 条线横穿 MCU 本体，任何布线器都救不回来。

### 铁律三：退耦电容不能排成"竖墙"挡住扇出通道

LQFP 四周的退耦电容，若沿 `x = 常量` **垂直排成一列**，
每只 0603 占 y 向 55mil，3 只连起来 + keepout ≈ 343mil 的墙，
能把本来 421mil 宽的扇出通道压到 83mil（只够 5 条 8mil 线）。

三种解法，按优先级：

1. **转 90°**（脚距方向改为水平）→ 单只 y 向只占 30mil；
2. **y 拉开 ≥ 140mil**，留出可利用的横向缝隙；
3. **挪到芯片四角外侧**（转角处本来无引脚，天然不占通道）。

同理，**晶振、滤波电容不要横在 MCU 引脚阵列正前方 150mil 处** ——
那里正是扇出必经之路。实测把一条横在 U1 下边 150mil 处的
`C11 / X2 / C12` 障碍带下移 140mil，未通点对立刻改善。

### 布线规范的默认档位（2 层板，嘉立创常规工艺）

| 项 | 值 | 依据 |
|---|---|---|
| 信号线宽 | 8mil | 0.2mm |
| +3V3 线宽 | 16mil | 0.4mm |
| +5V / VBUS 线宽 | 24mil | 0.6mm |
| 最小间距 CLR | 6mil | 0.15mm，留足工艺余量（下限 0.1mm） |
| 过孔 | 盘 Ø0.6mm / 孔 Ø0.3mm | 24 / 12 mil |
| 扇出颈缩 | 距细间距焊盘（短边 ≤12mil）60mil 内一律 8mil | 否则粗线在 32mil 节距里数学上出不来 |

**keepout 半径公式**（写布线器时最容易搞错的一处）：
`R = 本线半宽 + CLR + 对端半宽`。电源网对端可能是电源（12mil），
信号网对端只可能是信号（4mil，因电源已优先布完）：

```js
const R = w/2 + (isPowerNet ? (CLR + 24/2) : (CLR + 8/2));
```

一刀切按 24mil 对端假设（`w/2 + 18`）会白扔 8mil/侧，密集区直接布不通。

### 布线器位掩码必须双向检查（超隐蔽的坑）

用两个 `Uint32Array` 给 >32 个网络做 keepout 位掩码时（bit0-31 / bit32-63）：

```js
// ✗ 错：nid<32 的网络完全看不见 nid≥32 的网络，会贴脸走线堵死对方
const w = nid < 32 ? m.m0[t] : m.m1[t];
return (w & ~bitOf(nid)) === 0;

// ✓ 对：本网所在字排除自身，另一个字必须全 0
const mine  = (nid < 32 ? m.m0[t] : m.m1[t]) & ~bitOf(nid);
const other =  nid < 32 ? m.m1[t] : m.m0[t];
return (mine >>> 0) !== 0 || other !== 0;
```

### 大面积布不通时的诊断顺序（照这个走，别瞎调参）

1. **空板可达性自检** —— 在**零走线、只有焊盘障碍**的状态下，对失败点对跑一次搜索：
   - `BLOCKED` → 几何问题（焊盘太密 / 板边留太少 / 禁入区过大）
   - `REACHABLE` → **顺序布线竞争**问题（后期网络被前期封死）
2. **迭代重排** —— 每轮把失败网络提权后全局重布，保留最优解。
   若几乎无效（本板实测 36→38），说明**瓶颈不在调度顺序**，立刻换方向，别继续调参数。
3. **障碍密度 ASCII 图** —— 把板面按 40mil 栅格化逐格标注
   `" "空旷 / "." 略密 / "o" 较密 / "#" 封死` 并叠器件名。
   一眼看出"哪条通道被谁堵住"，比读坐标数字快 10 倍。
4. **变量分离实验** —— 布局改动、引脚映射改动**分开做**，各自量化。
   本板实测：布局微调单独 36→36（无效）、映射单独 36→34、叠加 36→30 ——
   一次就能判断该往哪投人力。


## 常用 API 速查

### 层枚举 `EPCB_LayerId`

| 成员 | 值 | 成员 | 值 |
|---|---|---|---|
| `TOP` | 1 | `BOTTOM` | 2 |
| `TOP_SILKSCREEN` | 3 | `BOTTOM_SILKSCREEN` | 4 |
| `TOP_SOLDER_MASK` | 5 | `BOTTOM_SOLDER_MASK` | 6 |
| `TOP_PASTE_MASK` | 7 | `BOTTOM_PASTE_MASK` | 8 |
| `TOP_ASSEMBLY` | 9 | `BOTTOM_ASSEMBLY` | 10 |
| `BOARD_OUTLINE` | 11 | `MULTI` | 12 |
| `DOCUMENT` | 13 | `MECHANICAL` | 14 |
| `INNER_1` … `INNER_30` | 15 … 44 | `HOLE` | 47 |

> 这张表只为方便速查。**真正调用时仍要打开 `references/enums/EPCB_LayerId.md` 核对**，不要凭表背。

### 文档类型枚举 `EDMT_EditorDocumentType`

`dmt_SelectControl.getCurrentDocumentInfo().documentType` 返回这个。**先判断类型再选 API 域。**

| 成员 | 值 | 成员 | 值 |
|---|---|---|---|
| `HOME` | -1 | `BLANK` | 0 |
| `SCHEMATIC_PAGE` | 1 | `SYMBOL_COMPONENT` | 2 |
| `PCB` | **3** | `FOOTPRINT` | 4 |
| `PROJECT` | 5 | `PCB_2D_PREVIEW` | 12 |
| `PCB_3D_PREVIEW` | 15 | `PANEL` | 26 |
| `PANEL_3D_PREVIEW` | 27 | `PANEL_LIBRARY` | 29 |

> `-1`（HOME，起始页）= 没有打开工程；`3` = PCB（可跑 `PCB_*`）；`1` = 原理图页（可跑 `SCH_*`）。

### 关键签名（节选，完整版在 `references/_quick-reference.md`）

```typescript
// ── 图元创建（PCB，单位 1mil）
pcb_PrimitiveLine.create(net, layer, startX, startY, endX, endY, lineWidth?, primitiveLock?)
pcb_PrimitiveArc.create(net, layer, startX, startY, endX, endY, arcAngle, lineWidth?, interactiveMode?, primitiveLock?)
pcb_PrimitiveVia.create(net, x, y, holeDiameter, diameter, viaType?, designRuleBlindViaName?, solderMaskExpansion?, primitiveLock?)
pcb_PrimitivePad.create(layer, padNumber, x, y, rotation, pad, net, hole, holeOffsetX, holeOffsetY, holeRotation, metallization, padType, specialPad, solderMaskAndPasteMaskExpansion, heatWelding, primitiveLock)
pcb_PrimitivePour.create(net, layer, complexPolygon, pourFillMethod?, preserveSilos?, pourName?, pourPriority?, lineWidth?, primitiveLock?)
pcb_PrimitiveRegion.create(layer, complexPolygon, ruleType?, regionName?, lineWidth?, primitiveLock?)
pcb_PrimitiveString.create(layer, x, y, text, fontFamily, fontSize, lineWidth, alignMode, rotation, reverse, expansion, mirror, primitiveLock)
pcb_PrimitiveComponent.create(component, layer, x, y, rotation?, primitiveLock?)

// ── 每个图元类都有这套
.get(id) / .get([ids]) / .getAll(...) / .getAllPrimitiveId(...) / .modify(id, property) / .delete(ids)

// ── 文档整体
pcb_Document.save() / .zoomToBoardOutline() / .navigateToCoordinates(x, y) / .navigateToRegion(l, r, t, b)
pcb_Document.getPrimitiveAtPoint(x, y) / .getPrimitivesInRegion(l, r, t, b)
pcb_Document.autoRouting(props?) / .clearRouting(type?)   // BETA

// ── 层管理
pcb_Layer.getAllLayers() / .setTheNumberOfCopperLayers(n) / .setPcbType(type)
pcb_Layer.selectLayer(layer) / .setLayerVisible(layer) / .setLayerInvisible(layer)
pcb_Layer.modifyLayer(layer, { name?, type?, color?, transparency? }) / .addCustomLayer() / .removeLayer(layer)

// ── 网络
pcb_Net.getAllNetName() / .getAllNets() / .getNet(net) / .getNetLength(net)
pcb_Net.getPrimitivesByNet(net, types?) / .highlightNet(net) / .selectNet(net) / .getNetlist(type)

// ── 选中
pcb_SelectControl.getAllSelectedPrimitives_PrimitiveId()
pcb_SelectControl.doSelectPrimitives(ids) / .clearSelected() / .getCurrentMousePosition()

// ── DRC
pcb_Drc.check(strict: boolean, userInterface: boolean, includeVerboseError: false) → Promise<boolean>
pcb_Drc.check(strict, userInterface, true)  → Promise<Array<any>>   // 带明细
pcb_Drc.getAllRuleConfigurations() / .getNetRules() / .getRegionRules()
pcb_Drc.createNetClass(name, nets, color) / .createDifferentialPair(name, posNet, negNet)

// ── 制造文件（都返回 File）
pcb_ManufactureData.getGerberFile(...) / .getBomFile(fileName?, 'xlsx'|'csv', ...) / .getPickAndPlaceFile(...)
pcb_ManufactureData.get3DFile(fileName?, 'step'|'obj', ...) / .getDxfFile(...) / .getNetlistFile(...)
pcb_ManufactureData.placePcbOrder(interactive?, ignoreWarning?) / .placeSmtComponentsOrder(...)
```

**导出文件的落盘**：这些接口返回的是浏览器 `File` 对象，直接经桥回传通常**无法完整序列化**。正确做法是在 EDA 侧就地调 `eda.sys_FileSystem.saveFile(file, fileName)` 触发保存流程；或者把 `File` 转成 base64 字符串再回传（大文件慎用）。

### 工程与文档

```typescript
dmt_Project.getCurrentProjectInfo() / .getProjectInfo(uuid) / .openProject(uuid) / .createProject(...)
dmt_Team.getAllTeamsInfo() / .getAllInvolvedTeamInfo()
dmt_Folder.getAllFoldersUuid(teamUuid)
dmt_Project.getAllProjectsUuid(teamUuid, folderUuid?)

dmt_Pcb.createPcb(boardName?) / .getAllPcbsInfo() / .getCurrentPcbInfo() / .copyPcb() / .deletePcb()
dmt_Board.createBoard(schematicUuid?, pcbUuid?) / .getAllBoardsInfo() / .getCurrentBoardInfo()
dmt_Schematic.createSchematic() / .createSchematicPage(schematicUuid) / .getAllSchematicPagesInfo()
dmt_EditorControl.openDocument(documentUuid) / .activateDocument(tabId) / .zoomTo(x, y, scale)
dmt_SelectControl.getCurrentDocumentInfo()
```

> **找工程按什么顺序来**（实测）：
> 1. `dmt_Project.getAllProjectsUuid()` **不是**无参全局枚举器，直接调不可靠。
> 2. `dmt_Team.getAllInvolvedTeamInfo()` 在起始页状态下会抛 `TypeError`（见规则 2）。
> 3. 稳妥路线：先 `dmt_Team.getAllTeamsInfo()` 拿 team，再 `dmt_Folder.getAllFoldersUuid(teamUuid)` 拿 folder，
>    最后 `dmt_Project.getAllProjectsUuid(teamUuid, folderUuid)`，逐个 `getProjectInfo(uuid)` 比对名字。
>    注意用 `info.friendlyName || info.name` 取名字。
>
> **更省事的做法**：直接问用户工程名，或让用户在 EDA 里把工程打开，然后 `dmt_Project.getCurrentProjectInfo()` 一步到位。

**`openProject(uuid)` 可能丢弃当前工程里未保存的改动** —— 调之前先问用户。

### 原理图

```typescript
sch_PrimitiveComponent.create({libraryUuid, uuid}, x, y, subPartName, rotation, mirror, addIntoBom, addIntoPcb)
sch_PrimitiveWire.create(...)
sch_PrimitivePin / PrimitiveText / PrimitiveRectangle / PrimitiveBus / PrimitiveAttribute ...
sch_SelectControl.getAllSelectedPrimitives_PrimitiveId()
sch_Drc.check(...) / sch_Netlist.* / sch_ManufactureData.*
```

**坐标单位是 0.01 inch**，见规则 3。

### 库与器件检索

```typescript
lib_LibrariesList.getAllLibrariesList()
lib_Device.search("STM32", libraryUuid?, classification?, symbolType?, itemsOfPage?, page?)
lib_Device.getByLcscIds("C12345")        // 按立创编号查
lib_Device.searchByProperties({...})
lib_Footprint.search("0402") / .getRenderImage({footprintUuid, libraryUuid})
lib_Symbol.get(uuid)
```

## 直接改工程源文件

如果任务不是"用 API 操作"而是"分析/生成/修改 EasyEDA 工程源"，看 `format/`：

- `format/index.md` —— 总览与版本说明
- `format/project/` —— 工程结构、meta、blob、变体、分组
- `format/schematic/` —— 原理图源格式（结构、导线、图形、引脚、器件、表格）
- `format/pcb/` —— PCB 源格式（图元、焊盘与过孔、图形、文字、属性、规则、拼板）

**V3 格式要点**：整个工程存在一份**日志文档**里，每行是两个 JSON 对象用 `||` 拼接 —— 外层 `{type, id, ticket}` 供最终一致性框架用，内层是原子数据。每行必须以 `DOCHEAD` 文档头开头。删除 = 把内层数据置为空串 `""`。

## 失败处理

| 情况 | 动作 |
|---|---|
| 文档里查不到的 API 方法 | **立刻停** —— 告知用户这个 API 不存在，别猜 |
| 读完签名仍不确定调用方式 | **停止生成** —— 回去再读文档 |
| 检测到被禁的浏览器 API | 自动换成 `eda.sys_*` 等价物 |
| 菜单 ID 冲突 | 加前缀区分（如 `my-plugin-home`） |
| 权限被拦 | 告知用户可能需要更高版本或授权 |

**永远不要猜 API 签名。** `references/classes/` 里没有的，就当它不存在。

**超时（默认 30s）排查顺序**：文档是否打开 → 文档类型是否匹配 → 工程是否已 `openProject` → 拆小操作。

**连续调用同一 API 都失败、但别的 API 正常、且调用方式与文档完全一致** → 大概率是**权限拦截**，不是代码 bug。告知用户可能需要更高授权版本。

## 会话收尾

桥接服务常驻会占资源。如果用户**连续 3 轮**聊的都是跟 EDA/PCB 无关的话题，主动问一句要不要关掉桥：

> "看起来我们已经离开 EDA 话题了，桥接服务还在后台跑着，要我停掉释放资源吗？"

**不要自动关。** 用户可能还会切回来。确认后再关：

```bash
for port in $(seq 49620 49629); do
  pid=$(lsof -ti :$port 2>/dev/null)
  if [ -n "$pid" ]; then kill $pid; echo "桥已停止 (PID: $pid, 端口: $port)"; break; fi
done
```

## 参考资料导航

| 路径 | 内容 | 什么时候看 |
|---|---|---|
| `references/_index.md` | 全量索引：127 类 / 72 枚举 / 143 接口 / 32 类型 | 找"该用哪个类" |
| `references/_quick-reference.md` | 所有方法签名（2992 行） | 速查签名 |
| `references/classes/*.md` | 单类详细文档（含返回值、备注） | **调用前必读** |
| `references/enums/*.md` | 枚举成员与值 | 用到枚举时 |
| `references/interfaces/*.md` | 复杂参数类型 | 参数是对象时 |
| `references/types/*.md` | 类型别名 | 同上 |
| `format/` | 工程源文件格式规范 | 直接改源文件时 |
| `guide/` | 扩展开发指南 | 写 `.eext` 插件时 |
| `user-guide/` | 扩展安装使用 | 用户问怎么装扩展时 |
| `scripts/bridge-server.mjs` | 桥接服务（Node.js） | 启动/排查连接 |
| `references/_upstream-SKILL-en.md` | 上游英文原版 SKILL.md | 内容有疑义时对照 |

**命名空间速记：**

| 前缀 | 域 | 代表类 |
|---|---|---|
| `DMT_` | 文档树 / 工程管理 | Board、Pcb、Project、Schematic、EditorControl、SelectControl、Team、Folder、Panel、Workspace |
| `PCB_` | PCB 与封装 | Document、Drc、Layer、Net、Primitive\*、SelectControl、ManufactureData、MathPolygon、Event |
| `SCH_` | 原理图与符号 | Document、Drc、Net、Netlist、Primitive\*、SelectControl、SimulationEngine |
| `LIB_` | 器件库 | Device、Symbol、Footprint、3DModel、Cbb、LibrariesList、Classification |
| `SYS_` | 系统 | Dialog、FileSystem、IFrame、Message、Storage、Unit、Window、Log、I18n、Timer |
| `IPCB_` / `ISCH_` | 图元接口（对象形态） | PrimitiveLine、PrimitivePad、PrimitiveVia… |
| `EPCB_` / `ESCH_` / `EDMT_` / `ESYS_` | 枚举 | LayerId、PrimitiveType、PadType、EditorDocumentType… |

## 扩展开发（`.eext`）要点

写嘉立创EDA 扩展时，主进程里**禁止**用标准浏览器 API，换 EDA 提供的：

| 用途 | ❌ 别用 | ✅ 改用 |
|---|---|---|
| 取用户输入 | — | `eda.sys_Dialog.showInputDialog()` |
| 让用户选择 | — | `eda.sys_Dialog.showSelectDialog()` |
| 提示信息 | `alert()` | `eda.sys_Dialog.showInformationMessage()` |
| 确认操作 | `confirm()` | `eda.sys_Dialog.showConfirmationMessage()` |
| 弹 toast | 操作 DOM | `eda.sys_Message.showToastMessage()` |
| 存数据 | `localStorage` | `eda.sys_Storage.setExtensionUserConfig(key, value)` |
| 自定义 UI | 操作宿主 DOM | `eda.sys_IFrame.openIFrame()` |
| 打开链接 | `window.open()` | `eda.sys_Window.open()` |

**IFrame 里直接用 `eda`，不要用 `window.parent.eda`** —— EasyEDA 会把 `eda` 注入 iframe 上下文。主进程 ↔ IFrame 是两个隔离上下文，传数据用 `eda.sys_Storage` 当桥梁。

Node.js 版本要求 ≥ 20.17.0；工程初始化流程见 `guide/how-to-start-for-ai.md`。

## 与上游的差异

本技能派生自 JLCEDA 官方 `easyeda-api` skill v1.1.36，改动如下：

- SKILL.md 改写为**中文**，主线收敛到**画 PCB**；
- 补齐上游 README 与实际文件不符的路径（上游 README 写 `server/index.mjs`、`AGENTS.md`、`docs/`，实际只有 `scripts/bridge-server.mjs`）；
- 明示 WorkBuddy 不注入 `CLAUDE_SKILL_DIR`，路径一律用绝对路径；
- 上游原文留档在 `references/_upstream-SKILL-en.md`。

**上游更新时**：对比 `references/_upstream-SKILL-en.md` 与新版本，把 API 变化同步到本文件。`references/`、`format/`、`guide/`、`scripts/` 可直接整目录覆盖。
