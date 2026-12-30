# 踩坑全记录（症状 → 根因 → 修复 → 证据/教训）

> 本文件是 2026-12-16 这次「原理图→4 层 PCB→丝印/机械→Gerber」约 5 小时实战中**实际踩过的全部错误**。
> 同类任务开工前先通读一遍，能省掉大半返工。编号 `P-01` 起，可在复盘中引用。

---

## A. 环境 / CLI / 交互

### P-01 `--timeout` 单位误写导致秒级任务必超时
- 症状：调用立刻返回 `REQUEST_TIMEOUT`。
- 根因：`lceda-pro invoke --timeout 60` 被当作 **60 毫秒**（单位是 ms）。
- 修复：统一 `--timeout 180000`（3 分钟）。
- 教训：CLI 参数单位不要凭直觉，先看 help / 实测。

### P-02 截图命令用 bash 变量拼路径，写到 /tmp 找不到
- 症状：`sight.py shot --out "$W/x.png"` 后本地找不到文件。
- 根因：变量在当前 shell/调用链里未按预期展开。
- 修复：直接传明文字符串绝对路径（正斜杠），并加 `--from-screen`。
- 教训：产出路径不要经过多层变量拼接；写盘后立刻 `ls` 校验。

### P-03 截图拿到旧画面 / 窗口最小化报错
- 症状：截出来是加入丝印前的旧界面；或报窗口 minimized。
- 根因：`emWin/PrintWindow` 抓的是旧缓冲；`lceda-pro activate` 之前窗口被最小化。
- 修复：先 `lceda-pro activate` → `zoomTo` 后 sleep ~1 s → `sight.py shot ... --from-screen`。
- 教训：截图只能当"外观佐证"，结论以 API 回读为准。

### P-04 `zoomTo` 参数/API 选错，几次截到空白画面
- 症状：`zoomToRegion` 不改变视图；`zoomTo(350,860,6.4)` 视口飞到别处；连续几次空白截图。
- 根因：`zoomToRegion` 无效；`zoomTo(x, y, scale, tabId)` 的 x,y 实测要**数据坐标×100**，scale 约等于显示百分比（6.4≈638%）。
- 修复：`zoomTo(350*100, 860*100, 6.4, tabId)`；tabId 从 `getSplitScreenTree()` 取；异常时 `zoomToBoardOutline()` 复位。
- 教训：视图类 API 先用小步试探，不要连续盲调。

### P-05 只查 `Object.keys(eda)` 误判 API 不存在
- 症状：`pcb_ManufactureData` 的方法（导出 Gerber/BOM/坐标）探测不到，以为不支持导出。
- 根因：这些方法在**原型**上，`Object.keys` 只列自有属性。
- 修复：沿原型链 `getOwnPropertyNames` 逐级收集；或直接 `lceda-pro doc` 查 API。
- 教训：JS API 探测要含原型链，先用 `doc` 再动手。

### P-06 生成 JS 脚本时括号/引号错误
- 症状：EDA 执行报语法错误 / 无返回。
- 根因：Python 拼 JS 字符串时多写 `)`（`('n='+s.length):'?']);});`）、heredoc 转义错。
- 修复：脚本写盘后 `tail`/肉眼核对关键闭合行；复杂结构改用数据文件 + 通用模板加载（`const A = <JSON>;`）。
- 教训：**数据与模板分离**（JSON 内联进模板），比手拼 JS 稳。

---

## B. 原理图 / 桥接

### P-07 网表刚 save 读到 `$1Nxxxx` 自动名，误以为网表坏了
- 症状：第一次读网表全是 `$1Nxxxx`。
- 根因：save 后网表异步生成，约需 3 s。
- 修复：`save_wait` 等 3 s 后重读；第二次即正常。
- 教训：写入后给异步派生数据留等待窗口。

### P-08 原理图脚序多次改版，PCB 侧需同步
- 症状：编码器/蓝牙/MPU 脚序与网络改了 3 版（v3→v5），若不回灌 PCB 连接表会出现错连/漏连。
- 修复：以最终版为准（编码器 1=MOTORx_P,2=GND,3=ENCx_B,4=ENCx_A,5=+5V,6=MOTORx_N；MPU 1 脚 +3V3），同步更新 `layout*.py`、`route_main.py` 连接表、封装脚名。
- 教训：原理图每次改网表后必须重跑逐脚网表比对并同步 PCB 数据。

---

## C. 几何 / 坐标系

### P-09 矩形多边形 `['R',x,y,w,h,0,0]` 语义搞反（最贵的一次）
- 症状：铺铜/板框写错位，整板偏移；此前还把错误结论写进 memory。
- 根因：误以为 `x,y` 是中心点；实际是**矩形上边起点，向 −y 延伸**。整板正确写法 `['R',0,3937,3937,3937,0,0]`。
- 修复：全部按"上边起点"改写并验证。
- 教训：坐标语义必须用回读（多边形顶点/渲染）验证后再固化。

### P-10 POLYGON 焊盘顶点变换写错，焊盘膨胀成 3000+ mil 堵死整板
- 症状：`modify_geom.py` 平移 J3 后，`reroute.py` 首轮 **14 条 FAIL**，`endpoint_nodes` 对焊盘返回 `starts=0`，整板无路可走。
- 根因：POLYGON 顶点是扁平 `[x0,y0,'L', x1,y1,...]`，旧代码对每个数值对误追加两次 x，产生 `[3435.828,3435.828,356.817,…]` 巨型多边形。
- 修复：数字**两两配对**处理、字符串 token 透传：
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
- 验证：修复后四个大焊盘恢复 ~23.6×51.2 mil（A4B9(3455.5,382.4)、B4A9(3644.5,382.4)、A1B12(3424,382.4)、B1A12(3676,382.4)），布线立即正常。
- 教训：改几何后**打印变换前后的 bbox/顶点数**做量纲检查（尺寸异常放大 10 倍以上必是 bug）。

### P-11 早期扫描脚本没处理 POLYGON，候选位置算错
- 症状：四角/底边"空旷位置"扫描结果不可信。
- 根因：`pad_dist` 只实现 ELLIPSE/RECT，POLYGON 直接返回 1e9；且 ELLIPSE/OVAL 用椭圆近似而非胶囊距离。
- 修复：补 POLYGON 点在多边形内/边距离；OVAL 用 capsule 距离；扫描后人工截图复核。
- 教训：分析脚本本身也要有 sanity check。

---

## D. 布线算法

### P-12 J3 细间距引脚被邻线封死（布线顺序错误）
- 症状：U5/J3 信号布到一半，`J3.A6 (DP)` 周围被先布的线堵死。
- 根因：先布远段，占满了 0.5 mm pitch 焊盘上方通道。
- 修复：**先做细间距焊盘扇出**到 y=575 空白带：CC1 A5(3500.8) 直上；DM B7(3520.5)/A7(3559.8) 直上 + y=575 横桥；DP A6(3540.2)→y=345 横桥→B6(3579.5)→直上；CC2 B5(3618.9) 直上。
- 教训：密脚/连接器先扇出后布远段；横桥走"外侧/下方"避让中间脚。

### P-13 虚拟端点层号错，连通性 split
- 症状：`conn_check.py` 报 `USB_CC2 split`。
- 根因：`vpad` 用了 `layer=12`（通孔），走线从底层出发，与顶层扇出短线断开。
- 修复：走顶层的虚拟端点用 `layer=1`；需要换层的通孔端点才用 `layer=12`。
- 教训：虚拟端点按"它代表哪一层的铜"设层，不是按"能不能换层"设。

### P-14 GND 短桩过孔与 VBUS 走线间距 0
- 症状：`validate.py` 报 via 冲突。
- 根因：cid238 过孔 (3400,545) 贴着 VBUS 走线。
- 修复：短桩改走 `y=575→(3420,565)→(3400,545)`，并重布 VBUS。
- 教训：短桩生成后必须跑 `validate.py`，不要只信布线器自身判定。

### P-15 旧结果遗留的悬空扇出短线（U3.23 / U3.47）
- 症状：DRC 报 Connection Error；两个 GND 扇出端没有过孔。
- 根因：历史布线留下的悬空 stub。
- 修复：找从焊盘引出的 GND cid −1 短线远端（距离焊盘 ≤20）作虚拟 pad，`route_stub(R,'GND',pv,8.0,radius=200)` 补过孔。U3.23 直接成功；U3.47 周边被 BT_STATE(层1)、PA2(层1)、+3V3、OLED 堵死，BFS 无可达点 → 拆 PA2 cid122 底段 → 补孔 → 重布 PA2。
- 教训：重布前先扫描"孤立铜端点"清单，别等 DRC 才发现；堵死时拆一条路再补。

### P-16 重跑重布脚本时基线被自己覆盖（严重流程错误）
- 症状：第二次跑 `reroute.py` 只删了 65/8 条（应为 85/10），GND 扇出短桩收集到错对象 (3676,382.4)。
- 根因：第一次成功后 `cp route_result_v8.json route_result.json` 覆盖了输入；脚本读 `route_result.json`。
- 修复：脚本固定读 **`route_result_final3_bak.json`**；收集短桩时限定 `min(d1,d2)<=20`。
- 教训：**输入基线只读不改**；输出永远另名 `_vN`；重布脚本必须幂等。

### P-17 重布后 lines 数量 1371 ≠ 1431
- 现象：以为丢线。
- 根因：EDA 自动合并首尾相连的共线段；属正常。
- 教训：数量核对用"vias 一致 + 飞线 0 + DRC 0"作为最终判据。

---

## E. 回写 EDA / 铺铜 / DRC

### P-18 过孔创建缺参数 → 网络悬空、大量 0 长飞线
- 症状：所有信号连通但 DRC Connection Error 181、飞线 121（GND 99 + +5V 22）且出现大量 0 长飞线。
- 根因：早期 `pcb_PrimitiveVia.create` 参数不全，过孔没被接入网络。
- 修复：必须用完整签名 `pcb_PrimitiveVia.create(net, x, y, 11.8, 23.6, 0, null, null, false)`（钻孔 11.8 / 外径 23.6 mil）。
- 教训：创建类 API 参数一律写全，创建后立刻回读属性/网络。

### P-19 `pcb_PrimitiveLine.delete(ids)` 一次删不干净
- 症状：`ldel:1344` 但 `left.lines:496`；再跑一次才到 0。
- 根因：接口单次处理上限/延迟。
- 修复：`t_clear_all.js` 分批 250 循环，轮询到 `left.lines==0 && left.vias==0` 再推送。
- 教训：批量删除/写入都要"循环到回读为 0 为止"。

### P-20 误判"纯 API 不能铺铜"，白让用户去界面手动重建
- 症状：`rebuildCopperRegion()` await 后 `PrimitivePoured.getAll()` 数量仍 0，于是下结论"API 生成不了铜皮"并写进 memory。
- 根因：判断口径错——`pcb_PrimitiveFill`/`PrimitivePoured` 计数为 0 不代表没铜；而且重建是异步的，需要等待数秒。
- 修复/真相：`await p.rebuildCopperRegion()` **有效**，重建后等待 5~6 s，再以 `pcb_PrimitivePour.getAll()` + `pcb_Drc.check(false,false,true)` 判定；DRC 从 52 条 Clearance Error 变 0。
- 教训：**不要用间接计数否定一个异步操作**；验证要等稳定并用权威判据（DRC/飞线）。

### P-21 首次 DRC Clearance Error 52 条
- 症状：推送完立即 DRC 报 52 条间距错；重建铺铜后变 0。
- 根因：旧铜皮残留未按新线/新孔裁让。
- 修复：每次改动后全部 pour `rebuildCopperRegion` → 等 5~6 s → save → DRC。
- 教训：铺铜是"派生数据"，任何几何变更后都要重建再看 DRC。

### P-22 JavaScript `sleep`/异步顺序
- 现象：rebuild 后立刻查 DRC 仍报旧结果。
- 根因：重建与 DRC 之间没有等待。
- 修复：脚本里 `await new Promise(r=>setTimeout(r,5000~6000))` 再 getDrc/getRatlines。

---

## F. 丝印 / 机械

### P-23 丝印文本创建 API 参数顺序靠猜
- 症状：探测脚本 `t_text_probe.js`/`t_str_try.js` 多次失败。
- 根因：正确 13 参签名是 **layer 在最前**：`create(layer, x, y, text, 'default', fontSize, lineWidth, alignMode, rotation, reverse, expansion, mirror, primitiveLock)`。
- 修复：查官方/`lceda-pro doc` 后按签名重写，一次成功。
- 教训：先用 `doc` 查签名，别靠试错。

### P-24 丝印压到走线 / 位号在板外
- 症状：J2 `1 +12V` 初放 (442,1036) 压在 VIN_12V 红色走线上；J2 位号在板外 (−50.7,948.1)。
- 修复：文本下移到 (442,1082)；位号移到板内 (16,1362,rot0)。
- 教训：加完丝印必须放大截图逐条检查"是否压焊盘/走线/出框"。

### P-25 安装孔先做、后补禁布区，返工一次
- 症状：放大检查发现铺铜只避让了孔壁，没有 Ø6 mm 无铜圈。
- 根因：先建 `PrimitivePad` 并重建铺铜，没先建 `PrimitiveRegion` 禁布区。
- 修复：补 4 个 `pcb_PrimitiveRegion.create(12, createPolygon(['CIRCLE',x,y,118]), [5,7], name+'_KEEP', 0, false)` → 再重建铺铜。
- 教训：**一次把几何约束建全再重建铺铜**（孔 + 禁布 + 板框），避免多轮重建。

### P-26 圆角板框改完，界面仍显示直角，一度以为失败
- 症状：polyline 已 setState_Polygon + save，画布看还是直角。
- 根因：EDA 画布缓存/重绘延迟。
- 修复：切页签/重开/缩放；用回读多段线点数（`getSource`）+ Gerber `GKO` 验证（首点 X=2.000 mm、四角圆弧）。
- 教训：界面 ≠ 数据；以存档回读 + 导出文件为准，并告知用户刷新。

### P-27 用户发来的截图只有空白板边，无法判读孔位
- 症状：用户说"铜柱可以放在这些位置"，但收到的 clipboard 截图 368×208（3.6KB）只有一条空白板边，没有任何标记。
- 处理：**没有瞎猜**——Python 扫描可放置点，画示意图 `m3_proposal.png`，用 AskUserQuestion 给 3 个选项让用户确认；随后用户又提出"下边中间一点、顶部空的"再调 MH3/MH4 到 1137/2800。
- 教训：输入信息不足 → 摆选项让用户拍板，比猜完再返工快。

---

## G. 导出 / 交付

### P-28 导出文件被 WPS/Excel 占用写不进去
- 症状：`open(p,'wb')` 抛 PermissionError。
- 修复：写 `PCB_开发板_BOM_最新.xlsx` / `PCB_开发板_坐标_PickPlace_最新.xlsx`，并明确告知用 `_最新`。
- 教训：导出前先探测可写；被占用要有降级命名方案。

### P-29 旧 Gerber 静默过期（129KB 无内层铜）
- 症状：`制板输出/PCB_开发板_Gerber.zip` 还是 19:33 的旧版，内层 G1/G2 `Copper Areas: 0`。
- 修复：任何改动后重导，解码校验 `size`，核对 zip 条目/大小/层内容；最终 393,797B 含四层铜。
- 教训：**交付文件的时间戳/内容必须与最终状态一致**，导出后必须抽检内容。

### P-30 输出目录/临时目录混乱
- 现象：`schwork` 527 个临时文件；`制板输出` 出现 `_最新` 副本；旧 memory 结论过期未更正。
- 修复：工作区根只保留 `制板输出/` 与 `复盘报告/`；skill 放 `.workbuddy/skills/lceda-pcb-fullflow/`；memory 及时更正（旧结论加"更正"）。
- 教训：临时产物与交付物分开；交付目录只放最终文件。

---

## H. 过程性错误（时间成本反思，约 5 小时）

| 根因 | 具体表现 | 应该怎么做 |
|---|---|---|
| **不先查文档，靠探测试错** | 丝印 create 参数、导出 API、域 API、铺铜判定都靠猜/试 | 先 `lceda-pro doc api`/本地 references 查签名；探测含原型链 |
| **结论下得太早** | "API 不能铺铜""delete 一次清完""焊盘形状没问题" | 用权威判据（DRC/飞线/bbox 量纲/回读属性）验证后再固化 |
| **改动不备份/基线被覆盖** | reroute 二次跑基线污染 | 输入只读、输出带版本号、脚本幂等 |
| **一次改太多，出错难定位** | 摆位+重布+铺铜+丝印混在一起 | 单步小闭环，每步回读计数 |
| **界面/截图当唯一判据** | 圆角显示旧、空白截图、旧画面 | 数据回读 + 导出文件为主，截图为辅 |
| **流程未模板化** | 重复写清线/重建/回读脚本 | 固化 `scripts/` 与 Runbook |
| **依赖输出计数判断** | fill 数量 0、lines 1371≠1431 | 以 DRC/飞线/连通性为最终判据 |

---

## I. 错误数量统计

- 记录在案：**30 条**（A 环境 6、B 原理图/桥接 2、C 几何 3、D 布线 6、E 回写/铺铜 5、F 丝印/机械 5、G 导出 3）
- 其中导致**整轮返工/大范围失败**的：P-10（焊盘膨胀）、P-16（基线污染）、P-20（误判铺铜）、P-29（旧 Gerber）。
- 可一次性避免（查文档/小步验证即可）的：P-01、P-09、P-20、P-23、P-25。

---

## J. STM32 板飞线攻坚（2026-12-17，三大布线器 bug + 布局规范）

### P-31 推送函数解包 dict chains 空跑（假成功/假失败之母）
- 症状：`eda_push` 返回 `{ok:0, err:[]}`；长线永远推不上 EDA，只 commit 本地；EDA 飞线数死活不降。
- 根因：`path_to_geometry` 返回 dict 列表 `{'layer':..,'pts':..}`，而推送用 `for layer, pts in chains` 解包 dict → Python 迭代 dict 的 **key**（layer='layer', pts='pts'），内层 zip 空 → 0 次 create、0 次 err。
- 修复：`ch['layer'] / ch['pts']` 显式取；pts 可能是扁平列表，先 `zip(pts[0::2], pts[1::2])` 归一。
- 教训：**推送/回写函数必须有单测（推 1 条已知线并回读计数）**；ok:0 且 err 空 = 循环体没执行 = 数据格式错。

### P-32 短线跳过推送只 commit 本地
- 症状：pts<4 的 1-2 段短线只进本地模型，EDA 上没有 → 飞线依旧。
- 修复：res[0] 非空一律推送；`ok>0 且 err 空` 才算成功。
- 教训：本地模型与 EDA 必须逐条同步，"太短不用推"是错觉。

### P-33 rip-up 只撕本地，EDA 残线仍在
- 症状：重布成功但 EDA 上旧线还在 → 与新线交叉短路 / DRC 报错。
- 修复：`rip_and_sync()`——被撕 cid 的线段/过孔按 net+坐标（±0.05mil）精确匹配删除 EDA 侧；回补 redo() 也要推送。
- 教训：**凡是本地模型变更（增/删/撕），都同步一份对 EDA 的等价操作**。

### P-34 焊盘层语义错误（翻面器件布错层）
- 症状：器件翻到底层后，布线器把底层 pad 当"双层"处理，起点节点/桩线层错乱，noroute exp 极小（几十就失败）。
- 修复：pad_cells 层映射唯一化：EDA layer 1→本地[0]，EDA layer 2→本地[1]，virt 路标 2→[1]、3→[0,1]。
- 教训：EDA 层码（1=Top,2=Bottom）与本地层码（0=Top,1=Bottom）的转换只写一处。

### P-35 LQFP 去耦电容挤占引脚走廊（布局规范）
- 症状：7 颗去耦电容横排摆在 U1 上下走廊 → 走线通道被吃掉三成 → 大量 noroute、rip-up 震荡。
- 正确做法（已验证）：电容翻**底层**、贴引脚内侧摆；via 打在引脚焊盘长轴延长线内侧 60mil（0.5mm pitch 时相邻 pad 内端距 via 34.6mil ≥ 24.1 需求）；电容电源 pad 正叠 via；相邻同网引脚（如 pin21/22）共享一个 via 用斜线接入；GND pad 正叠 via 留给铺铜。
- flip 行为实测：rot=0 flip 后 pad1 在 center_x−27.6；rot=180 flip 后 pad1 在 center_x+27.6。
- 教训：**顶层只留 IC+连接器+走线，小电容全部进底层**；走廊宽度是布线可行性的第一资源。

### 布线器修复后的实测效果
- 失败数 96 → 1（同一状态重跑对比）；fix_rat.py 已固化（ROUNDS/SECP 环境变量可调）。

---

## K. 全天失败的根因复盘（2026-12-17 STM32 板，最高优先级教训）

### P-36 双真相源失配 + 假判据（一整天白干的直接原因）
- 现象：本地布线模型"已布通 1374 段"，EDA 上飞线 200 从未下降；汇报一直用本地计数。
- 根因链：eda_push dict 解包 bug（P-31）→ 长线从未上屏 → 审计用本地模型（P-32/P-33 让失配扩大）→ 判据用了本地计数。
- **铁律：EDA 回读（ratlines/DRC/线段计数）是唯一事实源。任何推送操作后立即回读验证；每完成一条连线的"布线→上屏→回读"才算闭环；本地模型只是缓存。**

### P-37 审计盲区：整网无线不报
- 现象：ratlines 200 条的大头是"整网一根线都没有"的网（PA0×16、GND×30），audit 只检测"有线但分裂"。
- 修复：审计必须包含连通性全量检查——网内 pad 数≥2 但连通分量>1（含 0 线情况）都进 todo。或直接以 EDA ratlines 的 byNet 为 todo 源。
- 教训：**自检工具必须和最终判据（EDA）对齐**，否则漏项=漏活。

### P-38 一天白干的流程根因（对 H 节的补充）
1. 没有先跑"单条端到端小闭环"（1 条线布→推→回读）就批量跑，bug 放大 10 小时。
2. 需求每摇摆一次就全量返工；摇摆点应停下对齐方案再动。
3. 自研布线器 10+ 个补丁越补越脆；能基于成品参考设计改就不从零自研。
4. 布局级问题（器件占走廊）要当天第一时间修，拖到下午会连带出层语义新 bug。

### 给下一块板的开工清单
- [ ] 先定方案+BOM+布局草图，用户确认后再动 EDA
- [ ] 布线前先做 1 条测试连线的"布→推→回读"闭环验证
- [ ] 每轮结束以 EDA ratlines 计数汇报进度
- [ ] 小电容一律底层、远离 IC 引脚走廊
- [ ] 优先复用成熟参考设计

---

## L. 原理图→PCB 桥接路线正误（2026-12-19 MSPM0 板实测，推翻此前结论）

### P-39 "器件进不了 PCB"的正确路线（此前三条失败路的总结论已被推翻）
- 此前结论：importChanges(true) 恒 false、pcb_Net.setNetlist("JLCEDA", nl) 不落器件、PCB 直建焊盘无 setState_Net —— 三条路都不通。
- **实测正路（6.3 s 完成 47 器件/279 网络脚全量搬运）**：
  1. `pcb_PrimitiveComponent.create({libraryUuid, uuid}, layer, x, y, rot, false)` —— 引用必须是**对象**，不接受裸 uuid 字符串；
  2. 引用来源优先用**同工程原理图网表**：`{libraryUuid: 网表.projectId, uuid: components[gge].props.Device}`（47/47 命中，零兜底）；系统库路线 `searchByProperties({supplierId})` + `getSystemLibraryUuid()` 作兜底；
  3. 位号：库默认位号与原理图不同（F1/L1/J5 库默认都是 U1）→ `toAsync().setState_Designator()` 显式改写；
  4. 网络：**`IPCB_PrimitivePad.setState_Net`（beta）存在且可用**——"PCB 侧焊盘无 setState_Net"是误记。逐 pad `toAsync().setState_Net(net)` + `await done()`。
- 证据：回读 getAllPins 逐脚 diff = MISSING 0 / EXTRA 0 / MISMATCH 0；pcb_Document.save() true。

### P-40 dmt_EditorControl.waitForDocumentReady 参数名
- 传 `{timeout: 60000}` 报 `INVALID_PARAM: timeoutMs 必须为正数（毫秒）`——第 2 参是**位置数字** `waitForDocumentReady(uuid, 60000)`。

### P-41 网表 JSON 比对的陷阱
- JLCEDA 网表 `pinInfoMap` 的 key 是字符串引脚号；NC/悬空脚 `net` 为 `""`（falsy），比对时按"有网才比"处理，否则会假报 MISSING。
- 库默认位号冲突（多个器件默认 U1）在放置时会触发 EDA 自动改号，最终以 setState_Designator 后的回读为准。

---

## M. 布线大面积失败的布局级根因（2026-12-19 MSPM0 45×70 板实测）

### P-42 LQFP 符号脚序方向必须实测，不可凭惯例假设
- 症状：晶振/VCORE/VREF 电容按"1-16 左、17-32 下"惯例摆放，布线时 LFX_OUT 失败、VCORE 电容距脚 6mm+。
- 实测：本工程 LQFP-64 符号 17-32 在**右边**（下→上）、43-46 在**上边**（右→左）——与常见逆时针排布不同。
- 铁律：**摆晶振/贴脚电容前，先打印目标脚的 pad 实际坐标**（一次 JS 导出全部 pin 坐标），对号入座。sign: `U1.19 x=1110.4 y=1391.7` 一眼定边。

### P-43 MCU↔排针走廊禁止成列去耦电容
- 症状：排针相关 30+ 网布线全灭（0/1 edges），重跑无效。
- 根因：去耦电容成列放在 U1 与排针之间的走廊上；U1 相邻焊盘间隙仅 18mil 不可穿越 → 走廊被电容列切成 60mil 窄缝，容量远小于信号数。
- 铁律：去耦电容放 MCU **上/下两行**（走廊外侧），一行内横排中心距 ≥105mil（0402 pad 实为 31.5×35.4 方形，pad 中心距 55.2，含 CLEAR 8 后 105）；晶振/贴脚电容单独按 P-42 实测脚位就近摆放。
- 证据：电容移位后同一布线器无参数改动，失败网应大幅下降。

### P-44 布线大面积失败 → 先查布局，不死调布线参数
- 判据：失败网集中在"某类拓扑"（如全部跨板长网）→ 布局走廊问题；零星失败 → 布线参数/顺序问题。
- 顺序：打印失败网两端坐标 → 画走廊 → 数通道容量 → 改布局重推 → 只重跑失败网（从旧结果恢复已布网，不全量重跑）。

### P-45 复制脚本改参数后，内部隐式 import 仍是旧模块（静默错位，本次最险）
- 症状：router 参数化后（r_pcbgeo 355×552），r_router 内部 `from pcbgeo import *` 仍指向旧 788×788 副本 → 板边阻挡按 3937 算（右/上边界失效）、栅格数组与校验脚本尺寸不一致（索引越界/校验错位）。
- 铁律：**复制 skill 脚本改名后，第一件事 grep 所有 import 并指向新文件**；跑之前打印 `NX, NY, b0.shape` 三元组自证栅格一致。
- 关联：P-44。本次两轮布线浪费（40min）皆源于此 + 布局变更后未全量重布（增量恢复的线按旧几何画，穿新挪的 pad —— **布局变更必须全量重布**）。

### P-46 布局微调冲突：以脚本打印的模型 rect 为准，不要信手算
- 症状：Y1.2 与 Y2.1 重叠，手算 pad_abs 认为"应该分离 16.5"，怀疑检查器有 bug。
- 根因：手算用的是**旧一轮的 y 值**（1845），LAYOUT 实际已是 1900；检查器无误。
- 铁律：冲突调试先打印 4 个冲突 pad 的绝对 rect（x±w/2±CLEAR），核对 LAYOUT 当前值，**再**改坐标；"模型与手算不符"九成是手算用了过期输入。
- 微调套路：两冲突 pad 沿冲突轴分离量 = 两边半宽和 + 2×CLEAR(8)；一行放不下（如 C14.1 右缘 905.7 与 Y1.3 左缘 984.9 间仅 79mil < 0402 所需 102.7）就**把挡路的器件沿垂直方向挪出该行**（C14 下移 40mil），别在行内硬塞。

### P-47 器件旋转后 pad 形状宽高要交换（rot90 时 w/h 对调）
- gen_layout 的 shape_wh 之外还要 `if trot % 180 == 90: w, h = h, w`；rot=180 **不**交换。
- 漏掉会导致 rot90 器件的重叠检查全部用错矩形 → 漏报/误报。

### P-48 手动移动器件后 wire 不跟随 → 桩脱开错位串网（2026-12-19 J4 实锤）
- 症状：周工手动右移 J4 排针 +40 后，下排网名整体错 6 位并串网（J4.1 显示 PB3 应为 PB0）、35/37/39 灰桩断连；上排却"看起来正常"。
- 根因：**手动/脚本移动器件，已画的 wire 不跟随引脚**（与直觉的橡皮筋相反）。移动 40 后 J4.1 (x=1430) 恰好压在旧桩位 x=1430（net=PB3）上 → 并网。上排"正常"只是部分桩位置巧合 + 畸形长桩（2/4/6 处 y 跨 35）顶着。
- 修复套路（排针/多脚器件通用，q3_fix_j4.js 可复用）：
  1. `getElementsInRegion` 精确圈定该器件引脚区（region 避开邻器件桩位）→ 收集 `type==='Wire'` 的 primitiveId → `sch_PrimitiveWire.delete(ids)`；
  2. 移动器件到目标位置（setState_X/Y + done()）；
  3. **按基准网表 (引脚号→net) 逐脚重建桩**，坐标用 getAllPinsByPrimitiveId 实测值，net 直传（无 NetLabel）；桩长沿用该器件风格（上排 18 / 下排 12）；
  4. 验证三件套：`sch_Drc.check` ERC + 逐脚网表比对 + `getCurrentRenderedAreaImage` 目检。
- 陷阱：
  - `sch_PrimitiveWire.getAll()` 在原理图返回 0（不可用），必须用 region 查询；
  - region 查询对**页外元素不返回**（OBJECTOUTSIDESHEET 的页外垃圾 wire 用 API 删不掉，`delete` 返回 true 是假成功）；
  - 逐脚比对时基准 NC 脚的 net 是**空串**，过滤条件要写 `ref[k]` 非空，别只过滤 `'__NC__'`。

### P-49 PCB create API 签名（2026-12-19 v2 工程实测，与旧会话不同）
- **Line/Via 是 net-first**：`pcb_PrimitiveLine.create(net, layer, x1,y1,x2,y2, width, false)`；`pcb_PrimitiveVia.create(net, x, y, holeD, outerD, 0, null, null, false)`。layer 在第二位，别按 pad 的习惯 layer-first 传。
- **Polyline**：`pcb_PrimitivePolyline.create(net, layer, pcb_MathPolygon.createPolygon([x0,y0,'L',x1,y1,...]), width, false)`——多边形必须是**扁平数组含 'L'**（`[[x,y],...]` pairs 格式返回 undefined），net 第一位。
- 空板 `pcb_PrimitivePolyline.getAll()` 返回 **null**（不是空数组），必须 `|| []` 容错，否则 `.filter` 直接炸。
- 新建 Board（createBoard）**不生成 PCB 文档**（工程信息 pcb:null，getAll 返回 0/创建全挂）。要用工程里现成的 PCB 文档（Board1/PCB1）。打开 PCB 用 `activateDocument(tabId)`（tabId = `pcbUuid@projectUuid`，从 getSplitScreenTree 查），openDocument 不激活画布时 create 会拒。
- 器件 create **工程库路线失败**（`{libraryUuid: projectId, uuid: Device}` 报 [object Object]）；**系统库路线可用**：`searchByProperties({supplierId: LCSC})` + `getSystemLibraryUuid()` + `create({libraryUuid: sysLib, uuid}, layer, x, y, rot, false)`。
- **y=NaN 教训**：数据键名笔误（dy 顶掉 y0）导致 y=NaN，create 报错是莫名其妙的 "Cannot convert undefined or null to object"——**报错与根因完全不像**，先打印全部入参再猜。
- `lceda-pro invoke` 默认 60s 超时（结果丢弃但脚本还在跑），大批量必须 `--timeout 300000` + `--code-file x.js`。

### P-50 S2/S3 快速通道（本次实测耗时）
- 桥接 47 器件+279 网：31s（syslib 路线，LCSC 搜索缓存后逐件 create+setState_Designator+逐 pad setState_Net+回读验证）。
- 布局推送 47 器件（setState_X/Y/Rotation）：3.5s。
- 布局迭代全部离线（py 算焊盘预测+重叠+飞线 MST+交叉数），EDA 只做推送和几何回读（t11_export_geom.js）——**焊盘相对偏移 + CCW 旋转约定对拍 v1 实测 0 误差后可精确预测任意 pos/rot 组合**。

---

## N. 丝印避让 / 电源加粗 / 网表同步 / 导出（2026-12-25 STM32F103prj1 板实测）

> 样本：prj1 板（80×60 mm 双层 62 器件，3150×2362 mil），最终 475 线/20 过孔/2 铺铜/DRC `[]`/飞线 0/34 条丝印。
> 详细方法已沉淀为独立文档 **`references/silk-placement-guide.md`**（先读它再动手）。

### P-51 截图掩膜把自己新加的丝印/画布网络名当成"旧丝印障碍"（白绕一大圈）
- 症状：用 `silk_mask.bin`（截图像素掩膜）规划避让时，地图把我们刚建的 34 条标签全标成"旧墨迹"，又把沿走线的斜体网络名（`+5V`/`GND`/`VBUS_SW`）算成丝印，得出"到处都压字"的假结论；反之若掩膜截于建字前，则漏掉新字互压。
- 根因 ①画布的网络名叠加层是**编辑器显示**，不进 Gerber（`.GTO` 里没有）；②`z1.png` 生成时间（18:04:10）晚于建字脚本（18:03:59）11 秒，掩膜 18:05:52 才建 → 掩膜里已含新标签，却被当成"旧丝印基线"。
- 修复：抛弃"全局像素掩膜当真相"；真实丝印 = footprint 本体图形（API 取不到）+ Attribute 位号 + 自己的 String；边界用**定点切片扫黄 runs**（`r>200 && g>160 && b<110`）逐条量。截图/掩膜文件必须核对 mtime 与本轮操作先后。
- 教训：**辅助证据文件必须带"来源+时间"**；视觉判断前先问"这张图是操作前还是操作后截的？"

### P-52 footprint 本体丝印图形无法用 API 遍历
- 症状：`pcb_PrimitiveLine.getAll()` 过滤 layer 3 得 **0** 条；`Polyline` 只有板框 layer 11；以为排针/电容/开关的黄色框线是 Line 图元。
- 实测：本板 Line 475 全是铜（layer1 407 / layer2 68）；Pad 207；Component 62；Attribute 194（layer3）；String 34（layer3）；Pour 2；Region 4；Polyline 1（layer11）。**器件轮廓线画在 footprint 内部，不是独立图元**。
- 正解：本体轮廓只能"焊盘坐标 + 经验 margin（pad 半宽 + 20~30 mil）"或**截图切片扫描**；规划脚名带时以扫描 runs 为准。
- 顺带：`pcb_PrimitiveAttribute` 原型带全套 `setState_*`（X/Y/AlignMode/FontSize/Rotation/ValueVisible…）→ 位号可移动/缩放/隐藏（`toAsync()` 后 `done()`）。

### P-53 丝印标注 6 类压字实况（三轮才清，按此顺序一次做对）
| # | 压哪了 | 原因 | 修复（最终值） |
|---|---|---|---|
| 1 | 标题第一行压 BZ1 蜂鸣器圆弧 | 只看 x 不看大圆器件 | 标题三行整体下移 y=1905/1847/1800 |
| 2 | TP1–4 网络名看似贴着位号 | 误判：实测位号 153..191、标签 241..266，间隙 48 | 只需居中：锚 x=焊盘 x+10 |
| 3 | TP5 的 `VBAT` 字义错且贴焊盘环 | TP5 net 实为 `VBAT_SW` | 改 `VBAT_SW` fs26 右对齐 (1165,79) |
| 4 | J2/J3 脚名擦 C17/C18 圆角框（x 右沿 2809）、J3-GND 压 C20 框（底 1874） | 只看排针框 2876，没量旁边电容框 | 带 2820..2870，fs24 右对齐锚 2873；J3 GND 单独降基线 1869→1842 |
| 5 | J1 `BAT+/-` 压 C9/C11 框与本体双线 | 外侧空带只有 44~65 mil，fs26 放不下 | 移入本体框内左侧 (3002,410/508)；`3.7V 锂电池` 放框顶右上 (2975,670) |
| 6 | J5 脚名压盒底卡扣图形；SW1/2 `PA4/PA5` 压八边形底线 10 mil | 锚点选在轮廓线内 | J5 锚 2040→2000、`温度 3P`→1960；PA4/PA5 锚 2065→2042 |
- 铁律：**先量边界（runs）再选带，空带宽 − 字宽 ≥ 8~10 mil**；放不下按"缩字号(fs24) → 移本体框内 → 换侧"降级；HUMAN REVIEW 项（如框内标签装配后可能被座子盖）要在交付说明里点出来。

### P-54 电源线一次性加粗产生 142 条 Clearance Error → 改 DRC 反馈自适应回缩
- 症状：按目标一次把 +5V/+3V3/VBAT_SW/VBUS/BAT± 改宽（30~40 mil），DRC 爆 142 条（Track-Track 30、SMD Pad-Track 65、Track-Via 10、孔到线…），规则：线线 4 mil、线到贴片/过孔 6 mil、孔到线 6.9 mil。
- 修复：`scripts/widen/adapt_widen.py` —— 目标表 `TARGET={'+5V':40,'+3V3':30,'VBAT_SW':40,'VBUS':40,'BAT+':30,'BAT-':20}`、`MARGIN=0.5`；每轮 `setState_LineWidth`（只改有差异的）→ save → rebuildCopperRegion → 等 6 s → DRC → 对每条 Clearance Error 取 `explanation.param` 的 `shouldBe−minDistance` → `delta=2*deficit+MARGIN` → 对 `objs` 中属于目标网络的**线段**（hash == `getState_PrimitiveId()`）回缩，**不低于原宽**（按坐标 0.06 容差从旧 dump 反查原宽，双向匹配且不复用）；4 轮收敛到 clearance 0、others `[]`。
- 坑：`shouldBe` 是字符串（`">= 4mil"`），`parseFloat` 得 NaN → 正则 `/[0-9]+(\.[0-9]+)?/` 取首数；Pad/Via 的 hash 不在 lines 字典里自然跳过（只缩线）。
- 结果分布：+5V 40×21 段、VBUS 40×12、VBAT_SW 40×13、+3V3 30×32、BAT+ 30×15、BAT- 20×12；加粗后 DRC `[]`、ratTot 0。

### P-55 网表同步弹窗没点，Netlist Error 永不消（UniqueId 对齐只是前置）
- 症状：`pcb_Document.importChanges(uuid, force)` 返回 true，但 DRC 一直有 Netlist Error；逐脚比对 200/200 引脚 net 全同，只有元数据差异（Name/Symbol/Channel ID/PCB Layer/pin name/designRule 键序）。
- 根因：API 调用只触发同步，GUI 仍弹"确认导入信息 / 应用修改"确认框，**必须人点"应用修改"**（本板周工点了之后 Netlist Error 立即清零）。
- 前置动作：PCB 器件 `UniqueId` 与原理图对齐（`toAsync().setState_UniqueId('gge1'…)`）要做；同步前备份 `pcb/PCB1.epcb2` 与 `sch/Schematic1/P1.esch2`。
- 教训：**同步类 API 返回 true ≠ 已应用**；凡"调用后 GUI 可能弹窗"的接口，先问用户是否点了，再做下一步排查。

### P-56 导出 API 返回 File 对象 + 落盘细节
- 签名：`getGerberFile(fileName, silk=false, unit='mm', fmt={integerNumber:4,decimalNumber:5}, drillOpts={metallicDrillingInformation,nonMetallicDrillingInformation,drillTable,flyingProbeTestingFile}, layerConfigs, objectConfigs)`；`getBomFile(fileName,'xlsx')`；`getPickAndPlaceFile(fileName,'xlsx','mm')`。
- 返回的是 `File`：`await f.arrayBuffer()` → 分块 `String.fromCharCode.apply(null, sub)` + `btoa` → 带 `{name,size,type,b64}` 回来，Python `base64.b64decode` 写盘（模板 `scripts/export/export_manufacture.js` + `exp_common.js`）。
- 坑：`getPickAndPlaceFile('Pick_Place',…)` 返回的 `file.name` 是 `Pick_Place`（**无扩展名**），落盘自己补 `.xlsx`；BOM 正常带 `.xlsx`。
- 本板实测：Gerber zip 191353 B / 15 条目（GTL/GBL/GTO/GBO/GTS/GBS/GTP/GKO/GDL/GDD + Drill_PTH_Through.DRL + Drill_NPTH_Through.DRL + Drill_PTH_Through_Via.DRL + FlyingProbeTesting.json + PCB下单必读.txt）；BOM 9406 B（33 项/62 器件）；PnP 12773 B（62 行）。
- 校验：`zipfile.testzip()` 必须 None；`GTO` 字节数在加丝印后应显著变化（旧包静默过期，P-29）。

### P-57 零长线清理 + 贴片焊盘中心打 GND 过孔（缝地铜）
- 零长线：`Math.hypot(x2-x1,y2-y1) < 0.1` 的 `pcb_PrimitiveLine` 直接删（本板 3 条 PA3/PA2/VBUS），否则留假飞线。
- 盘中孔：`pcb_PrimitiveVia.create('GND', padx, pady, 12, 24, 0, null, null, false)` 建在 SMD 焊盘中心（U6.2 @ 1620,424.8）→ DRC **不报错**，铺铜重建后该点直连内层/底层地铜；本板 vias 20、DRC 0。
- 统计口径：`lines/vias/pours/nz/ratTot/drc` 五件套一条脚本回读（`pcb35_drcsum.js` / `pcb34_stats.js` 同类），每步 save 后都跑。

### P-58 截图与坐标标定（有效路线）
- 有效：`zoomToBoardOutline()` → 等 1.5 s → `dmt_EditorControl.getCurrentRenderedAreaImage()` 得 PNG Blob → b64 带出（`scripts/silk/shot_pcb.js` + `shot_now.sh` 一条命令）。
- 无效：`zoomToRegion` 白帧（两次输出同字节）；`zoomTo(x,y,scale,tabId)` 可用但 x/y 要 ×100、tabId 从 `getSplitScreenTree()` 取。
- 标定：每次对截图自动检测紫红板框像素 bbox 算 `sx=(px1-px0)/3150`、`sy=(py1-py0)/2362`（本板 `sx≈sy≈0.4978`），再 `px=px0+x*sx, py=py1-y*sy`；**禁止写死标定值**（截图尺寸随窗口变化）。
- 目检：`scripts/silk/crop_calib.py <x0> <x1> <y0> <y1> out.png src.png` 自动裁剪 + 3× 放大 + 100 mil 网格与坐标标注（PIL 用 `C:/Python314/python.exe`，workbuddy 的 python 无 PIL）。

### P-59 封装里的隐藏孔（layer12 SOLID CIRCLE）不在 pads 列表 → DRC "Slot Region to Track"
- 样本：智能门锁板 H4（OLED-TH_L27.8-W27.2）封装带 4 个 `FILL layerId=12 path:["CIRCLE",±458.66,( -22.051|-959.051),49.213]`，EDA 把它们当 Slot Region 参与 DRC；`pcb_PrimitivePad.getAll()` 看不到它们，布线器自然不避让 → PB6 走线过孔区，DRC 1 条 `Slot Region to Track`（minDistance 0mm, shouldBe >=0.3mm）。
- 修法：几何里加虚拟障碍 pad（`['ELLIPSE', d_mm, d_mil]`，net=''）。**半径要留足**：布线器 CLEAR=6.4mil(0.16mm) 而 DRC 对该规则要 0.3mm，直接按原尺寸 Ø98.4 放障碍仍报 0.222mm → 放大到 Ø112.6（=98.4+2*7.1）。
- 坐标换算：板坐标 = 器件中心 + R(angle)·footprint 局部坐标，标准 CCW（R270 即 (x,y)→(y,-x)）；用 DC2 的 3 个槽孔焊盘局部/板上坐标实测确认过。
- 检查手法：DRC 报的 obj2 后缀 = 器件实例 id + 封装内对象号（如 `20c36a4389bd2bc8e18` → 器件 id + e18）；直接去 `pcb/PCB1.epcb2` 里按 id 搜封装定义最省事。另：`pcb_PrimitiveRegion.getAll()` 是空的（禁布区才是 Region，Slot 不是）。
