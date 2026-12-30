# 嘉立创EDA 原理图→PCB 全流程技术手册

> 实测对象：4 层 100×100 mm「双路 520 编码器直流有刷电机驱动/开发板」（嘉立创EDA专业版工程「开发板」，PCB uuid `6b721f3ab474f5b4`，114 器件，板框 3937×3937 mil，坐标 y 向上）。
> 最终验收：走线 1371 条 / 过孔 270 个 / 铺铜 4 块 / 禁布区 4 个 / M3 安装孔 4 个 / R2 mm 圆角板框；DRC 全 0、飞线 0；Gerber/BOM/坐标已同步重导。
> 本文按「原理图布局 → 桥接 → PCB 布局 → 布线 → 校验 → 回写 → 铺铜/DRC → 丝印/机械 → 制造输出」记录每个环节的**数据、参数、命令与实证输出**，便于原样复现与迁移到别的板子。

---

## 1. 总体架构与数据流

```
原理图（EDA 页面 / 数据驱动脚本 layout*.py + engine.py）
   │  ① 逐脚网表校验（EDA 网表 vs 期望网表，0 错）
   ▼
PCB 几何快照  pcb_geom2.out   ← 含 114 个器件的中心/旋转/焊盘/网络/形状(si)
   │  ② 结构件摆位调整 modify_geom.py（备份 _v1）
   ▼
pcb_geom2.out（新摆位）
   │  ③ A* 布线器 router.py + route_main.py  → route_result_*.json
   │  ④ validate.py（几何合规）+ conn_check.py（电气连通）
   ▼
route_result_vN.json（segs/vias/fails）
   │  ⑤ push_gen.py → pcbjs/{00_moves,10_lines_*,20_vias_*}.js
   │  ⑥ lceda-pro invoke 清线 → 推送 → save
   ▼
EDA PCB（线 + 过孔）
   │  ⑦ rebuildCopperRegion（GND 内层2 / +5V 内层3 等）→ save → DRC / 飞线
   │  ⑧ 丝印文本、位号回板内、M3 安装孔、Ø6 禁布区、R2 圆角板框
   ▼
最终 PCB → ⑨ getGerberFile / getBomFile / getPickAndPlaceFile → 制板输出/
```

**核心原则**：几何计算（Python）与图形编辑（EDA JS API）分离；Python 产出的数据可离线校验到全 0，EDA 只负责"照单落笔"与最终 DRC 背书。

---

## 2. 环境与调用约定

### 2.1 工作目录与调用
- 工作目录：`<项目>/.workbuddy/tmp/schwork/`（下称 `$W`）。
- 调用格式（Git Bash）：
  ```bash
  export MSYS_NO_PATHCONV=1
  lceda-pro invoke --session <SESSION_ID> --code-file "$W/xxx.js" --timeout 180000 2>/dev/null | tail -1
  ```
- `--timeout` 单位**毫秒**；写 `60` 会被当 60 ms 直接 `REQUEST_TIMEOUT`。
- 代码文件约定：顶层 `await` 可用，**必须 `return`**，外层自动包成 `{"ok":true,"value":<return>}`；抛异常时 `ok:false` 带 `error`。大结果直接 `return JSON` 即可（本样本最大回读约几十 KB）。
- 一次 invoke 只做一类操作；批处理里 try/catch 汇总 `{ok, err}`。

### 2.2 截图与视图
- 激活：`lceda-pro activate`。
- 截图：`python <desktop-sight>/scripts/sight.py shot --hwnd 0x50756 --max-dim 1400 --rulers 0 --no-cursor --force --from-screen --out "<绝对Windows路径>.png"`；`--out` 必须传绝对路径（bash 变量展开异常时用明文字符串）。
- 整板：`await eda.pcb_Document.zoomToBoardOutline()`。
- 局部：`await eda.dmt_EditorControl.zoomTo(x*100, y*100, scale, tabId)`，实测参数是「数据坐标×100」（如 `(350,860,6.4)` 对准数据坐标 (350,860)、约 638%）；`zoomToRegion` 无效。zoomTo 后 sleep 约 1 s 再截，否则拿到旧画面。
- tabId 从 `eda.dmt_EditorControl.getSplitScreenTree()` 取（形如 `6b721f3ab474f5b4@a53e...`）。

---

## 3. 原理图阶段（布局经验）

### 3.1 组织方式
- 图幅 A3（0.01 inch 单位，`SHEET_W, SHEET_H = 1654×1170`），**先画模块分区框、再放器件**：`MODULES` 字典里按功能给 (x0,y0,x1,y1,标题)，如 `T1 12V 电源输入`、`T2 5V/5A 降压`、`M1 主控 STM32F103C8T6`、`M2 TB6612FNG`、`M3 520 电机/编码器接口`、`B1..B7 排针/按键/调试/OLED/蓝牙/MPU6050`。
- 数据驱动：`layout*.py` 定义器件表（位号/LCSC料号/x/y/rot/模块）、网表与网络；`engine.py` 做 5 单位栅格 A* 自动连线 + 网络符号摆放；`gen*.py` 生成 EDA JS 批量落图。
- 位号与料号表：`LCSC_INFO` 记录 料号→(类别, 规格)；新增器件先补表再布局。
- 迭代要点（v3→v5）：
  - 编码器 6 脚定义多次修改：最终 `1=MOTORx_P, 2=GND, 3=ENCx_B_RAW, 4=ENCx_A_RAW, 5=+5V, 6=MOTORx_N`；电机线并入 6P，删除独立 2P 电机排针。
  - 5V 编码器 A/B 进 3.3V MCU 用 1k 串 + 1.5k 下拉分压到 ~3.0V（电阻从 10k 上拉改 1k）。
  - 蓝牙 H9 6P：`EN/KEY, +5V, GND, TXD(→1k→PA10), RXD(←1k←PA9), STATE→PC15`。
  - MPU6050 H10：1=+3V3、3=PB10、4=PB11、7=AD0→GND、8=PC14；XDA/XCL 悬空。
  - 引脚悬空白名单要显式记录（如 J3.A8/B8、H10.5/6）。

### 3.2 网表校验（原理图出门禁）
- 从 EDA 读网表，与期望网表**逐脚比对**：`107 器件/352 引脚 → 0 错`；v4 升到 116/375；v5 回落到 114 器件/371 引脚，仍 0 错。
- 坑：`save` 后网表生成需要等待（约 3 s）；第一次读到 `$1Nxxxx` 自动名说明尚未生成完，**重读**即可，不要当成错误改图。
- 渲染走查：导出 SVG → HTML → 无头浏览器截图；不过最终以 EDA 实机页面为准。

### 3.3 原理图 → PCB 的桥接（重点）
1. **位号就是主键**：原理图位号（J1/J2/J3/U3/R25…）必须与 PCB 封装位号**完全一致**；PCB 侧 `pcb_PrimitiveComponent.designator` 是移动/查表主键。全流程出现的 `MODULES`、`LCSC_INFO`、`PART_MOVES`、`apply_layout.js`、`route_result` 都按位号关联。
2. **封装 1 脚极性与脚序**：原理图脚序改版（编码器/蓝牙/MPU）后，PCB 侧必须同步引脚定义与网络名；Type-C 脚名（A4B9/B4A9/A1B12/B1A12/A6/B6/B7/A7/A5/B5）要与焊盘号一致。
3. **悬空/NC 处理**：未用脚在几何里网络为空或 `__NC__`，不布线；如 J3.B8/A8 保持空心无走线；布线器里 `net` 为 `__NC__` 的焊盘当成障碍物（不连）。
4. **网表 → 几何**：PCB 侧用 `pcb_geom2.js` 导出焊盘快照 `pcb_geom2.out`（`{ok:true,value:{moved,list:[{ref,x,y,rot,pads:[{n,x,y,net,layer,pad,rot}]}]}}`），这是 Python 侧唯一事实来源。
5. **同步修改**：若原理图改网名/脚序，需同时更新 `route_main.py` 里的连接表与 `pcb_geom2.out`；只改一边会导致 `conn_check` 报 split 或 DRC Connection Error。

---

## 4. PCB 叠层与布局

### 4.1 叠层与铺铜
- 4 层：Top(1) – GND 内层2(15) – PWR/+5V 内层3(16) – Bottom(2)；信号全走 Top/Bottom，GND 与 +5V 靠内层铺铜连通。
- 铺铜 2 块：GND @ 层15（id `360828cc6d748759`）、+5V @ 层16（id `6492705af4dea65c`），矩形 `['R',0,3937,3937,3937,0,0]`（**x,y 是上边起点，向 −y 延伸**）。
- 导出的 Gerber 中 `Gerber_InnerLayer1.G1` / `G2` 有铜（旧版 129 KB 无内层铜；最新 393 KB 含全部）。

### 4.2 结构件布局（用户核心诉求）
| 器件 | 旧位置 | 最终位置 (mil) | 朝向 | 说明 |
|---|---|---|---|---|
| J1 DC 座 | (330,560) | **(427,560)** | 插口朝左 | 右移 97，丝印左沿贴板左边内 10 mil |
| J2 接线端子 | (约 340,1150) | **(101,1150), rot=90** | 进线口朝左 | 绕旧中心逆时针 90° 再平移；pin1 (101,1051.6) VIN_12V、pin2 (101,1248.4) GND |
| J3 Type-C | (3550,550) | **(3550,285)** | 插口朝下 | 整体 y−265，前缘伸出板下边约 16 mil |
| R25 | (3420,350) | **(3420,660)** | — | 原位置与 J3 实体/焊盘冲突，上移 310 |

J3 四个大焊盘中心（y−265 后）：A4B9(3455.5,382.4)、B4A9(3644.5,382.4)、A1B12(3424,382.4)、B1A12(3676,382.4)，各约 23.6×51.2 mil。

**通用布局准则（从本次经验固化）**
- 所有对外接口（电源座、接线端子、USB）优先定板边与开口方向，再摆内部器件；连接器**禁止被内部器件挡拆**、禁止插口朝板内。
- 改完要用边界检查：焊盘/丝印不能超出板框（J3 伸出的是外壳前缘，焊盘仍在板内/近边可焊）。
- 大电流路径（VIN/F1/TPS54560/L1/MOTOR）就近成块；MCU 四周留扇出通道；避开板边安装孔禁布圈。
- 局部避让优先"移小器件"而非"绕长线"（如 R25 上移）。

### 4.3 几何修改脚本（modify_geom.py）
- 从 `pcb_geom2_v1.out` 读入并写回 `pcb_geom2.out`；每类变换：平移 → 所有焊盘 x/y 同加；旋转 → 绕中心 `(dx,dy) → (-dy,dx)`（+90° CCW），并改 `rot`。
- **POLYGON 焊盘**顶点列表是扁平 `[x0,y0,'L', x1,y1,...]`：数字两两一组、字符串原样透传。
  ```python
  out=[]; pend=None
  for tok in pts:
      if isinstance(tok,(int,float)):
          if pend is None: pend=tok
          else: out += [pend, tok-265]; pend=None
      else:
          if pend is not None: raise ValueError('odd numeric')
          out.append(tok)
  ```
- 修改后打印每个器件中心/旋转/每个焊盘坐标与网络，肉眼对照。

---

## 5. 自研 A* 栅格布线器

### 5.1 栅格与代价
- 5 mil 栅格，`NX=NY=788`，`node = j*NX+i`；8 方向 `(1,0,+5),(1,1,+7.071),(0,1,+5),…` 禁 2×2 对角穿墙。
- 阻塞图 `build_blocked(net,width)`：半径 `R = CLEAR(6.4) + SAFE(0) + width/2`，对异网焊盘（SMD 仅顶层 / TH 双层）、走线、预留线、过孔 stamp；板边内缩 `EDGE(12)+width/2+SAFE`。
- `build_via_blocked`：半径 `R = CLEAR+SAFE+VIA_R(11.8)` 收集允许打孔点。
- 代价：步长距离 + `VIA_COST=55` 换层 + `TURN_COST=(0,3,8)` 按 45°/90° 加价；目标含虚拟端点（`virt=True` 的短桩/扇出端）。
- 线宽查表 `W_TABLE`：VIN_12V/12V_PROT/12V_SW_IN/+12V_SW/BUCK_SW/MOTOR1~2_P/N = 30；LDO_IN/VBUS = 20；BUCK_BOOT = 10；+3V3 = 8；其余 6。平面网络 GND/+5V 由铺铜连通。

### 5.2 关键接口
```python
from router import Router, load, route_connection, commit_geometry, route_stub
pads = load()                      # 读 pcb_geom2.out + PART_MOVES
R = Router(pads); R.segs = [...]; R.vias = [...]
(out, exp) = route_connection(R, net, pa, pb, width, max_expand=3000000, max_sec=40)
# out = (chains, vias)；成功后：
commit_geometry(R, net, width, chains, vias, cid)
nodes, exp = route_stub(R, 'GND', pad, 8.0, radius=200.0)   # 扇出短线+过孔，nodes 顶层平铺
```
- 虚拟端点：`dict(id,x,y,layer,net,virt=True,term=True,si=dict(kind='ELLIPSE',cx=x,cy=y,rot=0,w=6,h=6),cc=(x,y))`；顶层走线用 `layer=1`，可换层的通孔端点用 `layer=12`（`ELLIPSE 16×16`）。**`layer` 写错会让走线从底层出发与顶层扇出断开**（conn_check 报 split）。
- 连接表 `route_main.build_conns(pads)` 生成全部网表连接；重布时可只取自己需要的边。

### 5.3 重布（reroute.py）模式
- 输入：**备份基线** `route_result_final3_bak.json`（1389 段/260 过孔）。
- 保留过滤：受影响网络整网删（USB_DP_CONN/USB_DM_CONN/USB_CC1/USB_CC2/VIN_12V）；按 cid/坐标删局部段（VBUS cid 20/9001/−1；GND cid 238/239 与旧 J3 短桩；USB_DP_MCU cid14；+3V3 cid165 尾段；PA2 cid122 底段）。
- 重布顺序（示例）：
  1. J3 细间距扇出（先做，抢占 y=575 空白带）：CC1 A5(3500.8) 直上；DM B7(3520.5)/A7(3559.8) 直上 + y=575 横桥；DP A6(3540.2)↓y345 → 横桥 → B6(3579.5)↑ → 直上 y575（避开中间 A7）；CC2 B5(3618.9) 直上。
  2. J3 大 GND 焊盘短桩到 y=575 过孔：(3400,545)、(3700,575)。
  3. 依次 `do()`：V_CC1→R21、V_CC2→R22、V_DM→R23、V_DP→R24、VIN J1→F1、J2→F1、VBUS C41→J3 两大焊盘、其余 USB 连接、USB_DP_MCU R25→R24、+3V3 R25→虚拟端点。
  4. GND 短桩补孔（C26、R22）。
  5. 悬空扇出端补过孔：U3.23/U3.47 的 GND 短线末端——原位堵死时先拆挡路的 PA2 段再 `route_stub`，然后重布 PA2。
- 输出 `route_result_vN.json`，统计 `segs/vias/fails`；**通过后再** `cp` 为 `route_result.json` 并 `python push_gen.py`。

### 5.4 实证结果（v8）
- `segs 1431 / vias 270 / fails 0`。
- `validate.py`：bad width 0、seg-seg 0、seg-pad 0、via 0、edge 0。
- `conn_check.py`：split signal nets 0（GND/+5V 平面网络豁免）。

---

## 6. 校验脚本判据

| 脚本 | 检查 | 合格判据 |
|---|---|---|
| `validate.py` | 线宽(<5 mil)、异网段-段、异网段-焊盘、过孔(对焊盘/走线/过孔)、越界(11.8 mil) | 五项全 0 |
| `conn_check.py` | 每个网络的走线/过孔/焊盘几何连通分量（并查集） | 非平面网络 split=0 |

两脚本都 `from router import load`，即基于当前 `pcb_geom2.out` + `PART_MOVES`；几何文件改过必须重跑，否则校验基线是错的。

---

## 7. 回写 EDA 与 DRC 闭环

### 7.1 清旧线
- `pcb_PrimitiveLine.delete(ids)` 单次约删 250 条会残留（1344→496→0）；`t_clear_all.js` 分批 250 循环并返回 `{ldel,vdel,err,left:{lines,vias}}`，**必须轮询到 left 全 0** 再推新线。过孔一次可清完。

### 7.2 推送
- `push_gen.py` 产物：`01 00_moves.js`（PART_MOVES，`setState_X/Y` + save）、`10_lines_001..008.js`（每批 180，`eda.pcb_PrimitiveLine.create(net, layerNum, x1,y1,x2,y2, w, false)`，layer 0→1、1→2）、`20_vias_001..002.js`（每批 150，`eda.pcb_PrimitiveVia.create(net,x,y,11.8,23.6,0,null,null,false)`）。
- 每批回读 `{ok:180,err:[]}`；若有 err 必须停下来查参数。
- **过孔参数必须完整**（缺参的过孔不被 EDA 接入网络 → 0 长飞线 + Connection Error）。

### 7.3 铺铜重建与最终检查
- `t_final.js`：save → 遍历 `pcb_PrimitivePour.getAll()` 逐个 `await p.rebuildCopperRegion()` → sleep 5~6 s → save → 统计 → `pcb_Drc.check(false,false,true)` → 分页 `getRatlines({cursor})` 统计非零长度。
- 实证输出：`{"saved":true,"counts":{"lines":1371,"vias":270,"pours":2,"fills":0,"comps":114},"tot":0,"nz":{},"drc":[]}`。lines 1371 < 1431 是共线自动合并，正常。
- **铺铜状态以 `pcb_PrimitivePour.getAll()` + `pcb_Drc.check` 为准**；`pcb_PrimitiveFill` 数量为 0 不代表没铜。DRC 首次可能报 Clearance Error 52 条，重建铺铜后归 0（旧铜皮残留导致）。
- 若 DRC 报 Connection Error/孤立点：定位到具体网络（如 U3.23/U3.47 扇出短线末端无过孔），补孔/补线后重建铺铜。

---

## 8. 丝印与机械

### 8.1 丝印引脚标注
- 语法见 `eda-api-reference.md`；文本对象记录：`text/x/y/layer(3)/fontSize/lineWidth/alignMode(3)/rotation`。
- 放置原则：**贴近引脚、不压焊盘/过孔/走线、不超出板框、方向与器件插拔方向一致**；密集脚用竖排图例而不是每脚一个短字。
- 本板标注：
  - J1：`1 +12V`(588,640) fs30 lw5；`2 GND`(270,782)；`3 GND`(402,350)。
  - J2：`1 +12V`(442,1082)（初放 1036 压到 VIN 走线，后下移 46）；`2 GND`(442,1233)。
  - J3 右侧五行竖排（x=3768/3794/3820/3846/3872，y=320，fs22 lw4，rot=90）：`VBUS : A4B9 B4A9`、`GND  : A1B12 B1A12`、`D+   : A6 B6`、`D-   : B7 A7`、`CC1 : A5  CC2 : B5`。
- 位号（Designator 属性）：J2 原在板外 (−50.7,948.1,rot90)，移到板内 (16,1362,rot0)；J1(8.6,839.7)、J3(3356,413.1) 保持。

### 8.2 M3 安装孔 + 禁布区
- 用户先给文字"四角/底部中间"→ 截图只收到空白板边无法判读 → 我算候选并出示意图 + AskUserQuestion 确认 → 最终：MH1(197,3740)、MH2(3740,3740)、MH3(1137,197)、MH4(2800,197)。
- 孔：`pcb_PrimitivePad.create(12, name, x, y, 0, ['ELLIPSE',126,126], '', ['ROUND',126], 0,0,0,false,0,null,null,null,false)` → 非金属化、无网络、Ø3.2 mm。
- 禁布：`pcb_PrimitiveRegion.create(12, MathPolygon.createPolygon(['CIRCLE',x,y,118]), [5,7], name+'_KEEP', 0, false)`，R=118 mil≈3 mm 即 Ø6 mm。
- 行顺序：先建孔 → 建 4 个 Region → 重建铺铜 → save → DRC/飞线。高倍截图确认孔周出现无铜环。
- 净空自检（Python）：扫描候选点与所有焊盘/走线/过孔距离、板边距离，选 `copper_clear ≥ 118` 且 `edge ≥ 118` 的点（本次实际 ≥166）。

### 8.3 R2 mm 圆角板框
- 板框是 `pcb_PrimitivePolyline`（layer=11，id `9c7273dfc2f47a7c`），不是 Line。
- 用 4 段 1/4 圆弧（每角 16 段）替换矩形，`R=2 mm=78.740157 mil`，起点 `(R,0)`，顺时针逆时针闭合；构造 `['x0','y0','L',x1,y1,...]` → `eda.pcb_MathPolygon.createPolygon(arr)` → `q=p.toAsync(); q.setState_Polygon(poly); await q.done()` → save。
- 改完重建铺铜让铜皮按圆角裁剪；核验 Gerber `GKO` 首点 `X200000Y0D02`（=X 2.000mm）且四角为弧线。
- 外观：EDA 画布可能因缓存仍显示直角，切页签/缩放重绘或重开即可；磁盘数据与 Gerber 已确认圆角。

---

## 9. 制造文件导出与核验

- 脚本：`t_exp_g.js` → `eda.pcb_ManufactureData.getGerberFile('Gerber_开发板')`；`t_exp_b.js` → `getBomFile('Export_BOM','xlsx')`；`t_exp_p.js` → `getPickAndPlaceFile('Pick_Place','xlsx','mm')`。三个方法在原型上（`Object.keys` 探不到），直接调用即可。
- 返回 File 对象：脚本内 `arrayBuffer()` → 分块 btoa 拼 base64 → `return {size,name,b64}`；本地解码断言 `len==size` 再写盘。
- 文件被 WPS/Excel 占用时 `open(p,'wb')` 抛 PermissionError → 写 `<名>_最新.ext` 并明确告知用户用新文件；关闭占用后可覆盖回原名。
- 核验清单：
  - zip `testzip() is None`；条目 17 个（GTL/GBL/G1/G2/GTO/GBO/GTS/GBS/GKO/DRL 等）。
  - `GKO`：X 范围 [2.000, 98.000] mm（圆角后）、四角圆弧；`G1/G2` 有铜区域。
  - `Drill_NPTH_Through.DRL`：4 个 Ø3.2004 mm 孔，坐标 (5.004,94.996)/(94.996,94.996)/(28.880,5.004)/(71.120,5.004) mm。
  - `PickPlace` xlsx：J1/J2/J3/R25 新坐标与旋转（J2 rot=90、J3 y≈7.239 mm）。
  - 坐标文件顺序：元件在底面时角度/坐标符号按厂家格式；本次全在顶层。

---

## 10. 质量门禁总表（交付前逐项打勾）

1. 原理图网表逐脚 0 错；悬空脚有白名单。
2. PCB 几何与摆位：连接器靠边朝外；无器件重叠；POLYGON 变换成对；`pcb_geom2.out` 与 EDA 实机一致。
3. 布线：`fails=0`；`validate.py` 五项 0；`conn_check.py` split=0。
4. 回写：清线到 0；推送批次 0 err；lines/vias 回读合理；save 成功。
5. 铺铜：每个 pour `rebuildCopperRegion`；DRC 全 0；飞线 0（零长不算）。
6. 丝印：引脚编号清晰、不压焊盘/走线、图例在板框内；位号在板内。
7. 机械：4 个 M3 孔 Ø3.2 非金属化 + Ø6 禁布无铜环；R2 圆角；孔不碰铜（实测最近 ≥166 mil）。
8. 导出：Gerber/BOM/坐标均为最新；zip/DRL/GKO/坐标表核验通过。
9. 汇报：附实机截图 + 关键回执 JSON + 待用户操作事项（如有占用文件）。
