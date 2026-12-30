# 丝印标注实操指南（Silkscreen Placement Guide）

> 定版：2026-12-25，来自 STM32F103prj1 板（80×60 mm 双层、62 器件）从零标注 34 条丝印、3 轮修压字闭环。
> 适用：嘉立创EDA专业版（lceda-pro）PCB，经 `pcb_PrimitiveString` 加脚名/图例/标题，`pcb_PrimitiveAttribute` 挪位号。
> 配套：`references/eda-api-reference.md` §5（API 签名）、`scripts/silk/`（截图/裁剪/建字模板）、`scripts/widen/adapt_widen.py`（加粗）。

---

## 0. 三条铁律（先读）

1. **只认"真实丝印"。** 画布截图上沿走线显示的斜体网络名（`+5V`、`GND`、`VBUS_SW`…）是**编辑器叠加层，不进 Gerber**，不能当避让障碍；真实丝印只有三类：
   - 器件 footprint 自带的丝印图形（框线、圆环、极性标记、引脚号）——**API 遍历不到**（见 §2.2）；
   - `pcb_PrimitiveAttribute`：位号（Key=`Designator`）/ 值（Key=`Value` 或 Footprint），`getState_ValueVisible()==true` 才显示；
   - `pcb_PrimitiveString`：我们自己 create 的文字（layer 3/4）。
2. **丝印不参与 DRC。** `pcb_Drc.check` 对丝印压字、压焊盘**一律不报**。唯一验收手段是"截图 + 逐区放大目检"，不能拿 DRC `[]` 当丝印合格证。
3. **单一真相源。** 全部标注坐标只存在**一个 JS 脚本的 `C` 表**里（`[text, fontSize, x, y, alignMode]`）。改位置 = 改表 → 重跑（脚本先删全部 String 再全建，幂等，自带 34 条重建 ~1.9 s）。禁止手工零散补字。

---

## 1. 数据准备（动手前 3 分钟）

| 需要的数据 | 来源 | 备注 |
|---|---|---|
| 每个待标注焊盘的 `(n, x, y, net)` | `pcb_PrimitivePad.getAll()` 或已导出的 `pcb_geom_dump*.json` 的 `allPads` | **必须以实测为准**，别凭原理图/猜测（J1 实测 421=BAT+、519=BAT-，写反一半） |
| 现有可见位号 `(Key, Value, X, Y, Rot, FontSize, AlignMode, ValueVisible)` | `pcb_PrimitiveAttribute.getAll()` 过滤 `getState_Layer()==3 && getState_ValueVisible()` | 位号也会占位置，先看它压不压你的候选区 |
| 整板截图 | `scripts/silk/shot_pcb.js`（API 直接出图，见 §5） | 标定每次自动从板框像素算，不写死 |
| 焊盘/走线/丝印统计 | `Line(layer1/2)`、`Via`、`Pad`、`Component`、`Attribute`、`String` | 本板基线：475/20/207/62/194/34 |

**先核对网络再写字**：把脚名和 `allPads[des][i].net` 一一对表（本板 `J2=[+3V3,PB7,PB6,GND]`、`J3=[+3V3,PB6,PB7,GND]`——J2/J3 中间两脚是反的，不核对必错）。

---

## 2. 真实丝印边界怎么量

### 2.1 位号/值文本（Attribute）
- 实测量级：`fs45` 位号墨迹高 ~38 mil，宽 ≈ 字符数 × 0.69 × fs（ASCII）。
- 方向：`rot=0` 向右延伸；`rot=90` 从锚点向上（+y）延伸。
- 例：`TP1` fs45 @ (1301.9, 153.1) → 墨迹 x 1302..1425、y 153..191；`J2` fs45 rot90 @ (2875, 934.9) → x 2875..2920、y 935..1016。
- 位号**可以移动**：`a = attr.toAsync(); a.setState_X(x); a.setState_Y(y); await a.done()`；也能 `setState_FontSize/AlignMode/Rotation/ValueVisible`（本轮未改位号，仅查表避让）。

### 2.2 footprint 本体图形（框线/圆环）——必须靠截图扫
- `pcb_PrimitiveLine.getAll()` 在 layer 3 上是 **0 条**（它只含铜走线 layer 1/2）；`Polyline` 只有板框 layer 11。所以"排针外框、电容圆角框、开关八边形、测试点圆环"**API 拿不到坐标**。
- 可靠量法：截图上按颜色切片扫 runs（黄丝印 `r>200 && g>160 && b<110`，紫红板框另判）。模板：

```python
from PIL import Image
im = Image.open('z.png').convert('RGB'); px = im.load()
# 标定：板框紫红像素 bbox（crop_doc.py 同款）
xs=[];ys=[]
for y in range(0,H,2):
    for x in range(0,W,2):
        r,g,b=px[x,y]
        if r>110 and b>110 and g<90 and abs(r-b)<120: xs.append(x);ys.append(y)
px0,px1,py0,py1=min(xs),max(xs),min(ys),max(ys)
sx=(px1-px0)/BOARD_W; sy=(py1-py0)/BOARD_H      # BOARD_W/H = 板框 mil（本板 3150×2362）
X=lambda x: int(round(px0+x*sx)); Y=lambda y: int(round(py1-y*sy))

def scan_h(y,x0,x1):   # 沿水平线找黄色 runs（(起,止) mil）
    runs=[];on=False
    for x in range(x0,x1):
        r,g,b=px[X(x),Y(y)]; yel=r>200 and g>160 and b<110
        if yel and not on: s=x;on=True
        if not yel and on: runs.append((s,x-1));on=False
    if on: runs.append((s,x1-1))
    return runs
def yext(x0,x1,y0,y1): # 某矩形内的黄色行范围（找上下压线）
    ...
```
- 实测样例（本板）：J2 排针外框双线 `x=2876..2885 / 2896..2905`（右 3117..3144）；C17 圆角框 `x 2744..2809, y 1020..1137`；C20 框 `x 2784..2830, 框底 y≈1874`；SW1 八边形底边 `y 2090..2121`；J1 外框 `x 2886..2895 / 2906..2915`，顶边 `y≈610`。
- **别用"截图像素掩膜"当障碍表**（P-51）：掩膜会把画布网络名叠层算进去，而且截图时机若晚于建字，掩膜里已含你自己的新字。切片扫描**只针对你关心的那几条线**，结论最快也最可靠。

### 2.3 我们自己的 String 墨迹（用于算间距）
- 对齐锚含义（`pcb_PrimitiveString.create` 第 8 参 `alignMode`）：

| alignMode | 含义 | 锚点与墨迹关系（实测） |
|---|---|---|
| 3 | LEFT_BOTTOM | 锚 ≈ 墨迹**左下角**（墨迹向右、向上长） |
| 6 | CENTER_BOTTOM | 锚 x = 墨迹中心（有 ±10 mil 偏差，+号/窄字会使中心左偏）；锚 y 在墨迹底边**下方** 4~9 mil，墨迹在锚上方 ~0.85×fs |
| 9 | RIGHT_BOTTOM | 锚 x 在墨迹右缘**外侧** 2~3 mil |

- 字宽：ASCII ≈ 0.6~0.69 × fs / 字（P/B/G/数字 ≈0.69，`+`/`3` 较窄 ≈0.55）；CJK ≈ 1.0 × fs / 字；墨迹高 ≈ 0.85 × fs。
- 经验字号：主标签 fs34~42；排针脚名 fs28~36；**紧凑带最小可用 fs24**（高约 20 mil ≈0.5 mm，板厂可印）；标题 fs48~55。
- 快捷估位：`CENTER_BOTTOM` 标签要让墨迹中心在 (px,py) 时，锚取 `(px+10, py-12)`；`RIGHT_BOTTOM` 标签要让右缘落在 `xr` 时，锚取 `(xr+3, py-11)`。

---

## 3. 放置决策流程（从引脚到坐标）

```
对每个待标注对象：
  1) 定锚目标：焊盘中心 (padx,pady) 与朝向（排针竖直/水平、贴边/朝内）
  2) 选候选带（按优先级）：
     A 焊盘正外侧（板内侧方向），沿引脚排列方向逐脚对齐
     B 相邻轮廓之间的空带（如 排针外框 ↔ 旁边电容框 之间）
     C 连接器本体框内侧、紧贴焊盘左侧/右侧
     D 缩字号（fs30→26→24）塞进 A/B
     E 同侧换行/换角度（rot90）或移到对侧
  3) 量空带上下界：用 §2.2 的 scan_h/yext 在候选带中心扫 3~5 条线，确认两端边界
  4) 算字宽：宽 = 字数 × 0.69 × fs；要求 空带宽 − 字宽 ≥ 8 mil（两边各 ≥4，紧带时 ≥10 更稳）
  5) 定坐标：基线 = pady − 11（CENTER_BOTTOM 居中于焊盘）；RIGHT_BOTTOM 锚 x = 带右界 − 3
  6) 写进 C 表 → 重建 → 截图 → crop_doc.py 3× 放大目检
```

### 3.1 本板验证过的排版模板
| 场景 | 放法 | 实例 |
|---|---|---|
| 板边竖直排针（外侧无空间/靠板边） | 脚名放**外框线朝板内一侧**的空带，右对齐，与焊盘同高（fs24–30） | J2/J3：带 2820..2870（C17/C18 右沿 2809、排针线 2876），锚 `(2873, pady−11)`，fs24 |
| 排针旁有贴片电容（竖向 0603） | 脚名要避开电容**外框**（pad±(16+30)），不要只看电容焊盘 | C17 框 y 1020..1137、C18 框 y 1490..1595、C20 框 x 2784..2830 框底 1874——J2/J3/J3-GND 三轮踩坑全因它 |
| 板边水平连接器（XH2.54 2P） | 脚名放**本体框内侧靠左**（框宽够 80 mil），紧贴焊盘左侧 | J1：锚 `(3002,410)` `(3002,508)`，fs26，右对齐；外侧空带仅 44~65 mil 放不下（HUMAN REVIEW：装配后可能被座子盖住） |
| 测试点（Ø87 圆盘 + 既有 fs45 位号） | 网络名放焊盘上方、位号行再往上 15~20 mil；居中对齐焊盘 | TP1..4：位号 153..191，标签锚 y=232（墨迹 241..266）→ 间隙 48；`+5V@1370 +3V3@1500 GND@1630 BAT+@1760` |
| 靠板边的单个测试点 | 网络名放焊盘**侧方**，右对齐，字号缩到 26 | TP5 `VBAT_SW` 锚 `(1165,79)`，右缘离焊盘圆环 18 mil |
| 拨动开关/按键 | 脚名放本体轮廓**下方** 20~30 mil（先量轮廓底边！） | SW1/SW2 `PA4/PA5` 锚 y=2042（轮廓 2090，间隙 15）；SW3 `电池开关@(1950,285)`（盒线 324，间隙 10） |
| 板上空白区标题块 | 放板角，先查大圆器件（蜂鸣器/电解）的圆弧范围 | 标题 3 行左对齐 @(70,1905/1847/1800)，避开 BZ1 圆弧（底 1962） |
| 连接器功能说明（蓝牙 6P / 温度 3P） | 放在该排针脚名行下方或左侧空位，LEFT_BOTTOM/CENTER_BOTTOM | `蓝牙 6P@(1650,1985)`、`温度 3P@(2600,1960)`（下移到脚名行之下留 13 mil） |

### 3.2 放置避让优先级（冲突时先改谁）
1. 焊盘/过孔——绝对不能压（会印到焊盘上，焊接受影响）；
2. 已有位号（fs45，最占地方）——标签让位号，不要反过来（除非周工明确同意挪位号）；
3. 连接器本体框线/圆环——标签压框线极难看，宁可换侧/换字号；
4. 相邻器件外框（电容/电阻圆角框）——同上；
5. 铜走线/网络叠加层——**不用避**（丝印印在阻焊上，盖走线正常；叠加层是画布效果，不进 Gerber）。

---

## 4. 重建与目检闭环（每轮 2 分钟）

```bash
cd 板卡/<板>/work
# 1) 改 C 表 → 重建（先删全部 String 再建；返回 {"del":N,"ok":34,"err":[],"total":34}）
MSYS_NO_PATHCONV=1 'C:/嘉立创PCB/lceda-pro/lceda-pro.exe' invoke --session $SID \
  --code-file pcb75_silk3.js --timeout 60000
# 2) 整板截图（脚本内 zoomToBoardOutline + getCurrentRenderedAreaImage，~2 s）
./shot_now.sh z5
# 3) 按区域 3× 放大裁剪，逐张看（100 mil 坐标网格 + 边缘标注坐标）
C:/Python314/python.exe crop_doc.py 2650 2950 960 1400 c_j2.png z5.png
```
- **每轮只看改动区 + 相邻区**；每张裁图后对照 C 表逐条念一遍文本与网络是否对（脚序反了的错只有人能发现）。
- 3 处以上压字说明选带思路错了 → 回到 §2.2 先量边界再改，不要连续盲调坐标。
- 目检通过后再跑一次 `pcb_Drc.check`（确认加字/重建没动坏铜），本板三轮后 `[]`、`ratTot=0`。

---

## 5. 截图与标定（踩过的坑）
- 有效：`await eda.pcb_Document.zoomToBoardOutline()` → 等 1.5 s → `const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage()`（返回 Blob PNG）→ 读 `arrayBuffer` b64 带出。见 `scripts/silk/shot_pcb.js`。
- 无效：`zoomToRegion` 出白帧；`zoomTo` 的 x/y 要 ×100 且 tabId 要从 `getSplitScreenTree()` 取。
- `--timeout` 单位是**毫秒**，写 60 会立刻 REQUEST_TIMEOUT。
- **标定永远现算**：每次从截图紫红板框像素 bbox 算 `sx=(px1-px0)/3150`、`sy=(py1-py0)/2362`，不要写死（窗口大小/缩放变一次，写死值全废）。
- **截图时序**：截图文件 mtime 必须晚于本轮建字；掩膜/基准图千万别在自己建字之后截（本轮 z1.png 比建字晚 11 秒，导致把新加标签当成"旧丝印障碍"，白绕一大圈——P-51）。

---

## 6. 交付前丝印检查清单（逐项打勾）

- [ ] 每个连接器/排针的**每个脚**都有标签，且标签文本 == `allPads[des][i].net`（含 NC 标 `NC`）
- [ ] 测试点/开关/极性/标题块有说明文字
- [ ] 无标签与焊盘/过孔重叠
- [ ] 无标签与既有位号（TP/J/C/R/SW/U…）重叠
- [ ] 无标签压在器件本体轮廓线/圆环上
- [ ] 无标签压相邻贴片电容/电阻外框
- [ ] 标签之间不互相重叠；同排标签字号一致、基线一致
- [ ] 全部 String 在 layer 3（顶层丝印）且 `getAll().length` 与 C 表条数一致
- [ ] 目检截图（3× 裁剪）逐区存档；整板预览 PNG 归档 `成果/`
- [ ] 重跑 DRC `[]` + `ratTot 0`；重导 Gerber 后 `GTO` 大小/内容变了（旧文件会过期）

---

## 7. 本板最终 C 表（STM32F103prj1，2026-12-25 v3，34 条）

| 类别 | 文本 | fs | x | y | align | 说明 |
|---|---|---|---|---|---|---|
| 标题 | STM32F103C8T6 | 55 | 70 | 1905 | 3 | 避开蜂鸣器圆弧 |
| | 电源扩展板 V1.0 | 48 | 70 | 1847 | 3 | |
| | 2026.12 | 36 | 70 | 1800 | 3 | |
| USB | USB-C 5V输入 | 42 | 300 | 435 | 3 | USB1 上方空带 |
| TP1–4 | +5V / +3V3 / GND / BAT+ | 38 | 1370/1500/1630/1760 | 232 | 6 | 位号 TP1..4 上方 48 mil |
| TP5 | VBAT_SW | 26 | 1165 | 79 | 9 | 焊盘左侧，右对齐 |
| J4 | 5V PA3 PA2 GND NC NC | 36 | 1750…2250 步100 | 2040 | 6 | 盒外下方 |
| J4 注 | 蓝牙 6P | 36 | 1650 | 1985 | 3 | |
| J5 | GND PA0 3V3 | 36 | 2500/2600/2700 | 2000 | 6 | 下移到盒外 |
| J5 注 | 温度 3P | 36 | 2600 | 1960 | 6 | |
| J2 | 3V3 PB7 PB6 GND | 24 | 2873 | 1029/1129/1229/1329 | 9 | 带 2820..2870 |
| J3 | 3V3 PB6 PB7 GND | 24 | 2873 | 1569/1669/1769/**1842** | 9 | GND 压 C20，单独下移 |
| J1 | BAT+ / BAT- | 26 | 3002 | 410 / 508 | 9 | 本体框内左侧 |
| J1 注 | 3.7V 锂电池 | 24 | 2975 | 670 | 3 | 框顶上方空带 |
| SW1/2 | PA4 / PA5 | 34 | 1000 / 1330 | 2042 | 6 | 轮廓外 15 mil |
| SW3 | 电池开关 | 30 | 1950 | 285 | 6 | |
