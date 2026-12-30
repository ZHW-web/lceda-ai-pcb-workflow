# 案例记录：双路 520 编码器电机驱动开发板（2026-12-16）

- 工程：嘉立创EDA专业版「开发板」，PCB uuid `6b721f3ab474f5b4`；4 层 100×100 mm，114 器件，坐标 3937×3937 mil，y 向上。
- 工作目录：`<项目>/.workbuddy/tmp/schwork/`（原始 527 个文件，核心脚本已复制到本技能 `scripts/`）。

## 1. 最终状态（回读值）
| 项 | 值 |
|---|---|
| 走线 lines | 1371（布线器输出 1431，共线合并） |
| 过孔 vias | 270 |
| 铺铜 pours | GND@层15 id `360828cc6d748759`；+5V@层16 id `6492705af4dea65c` |
| 器件 comps | 114 |
| 禁布区 regions | 4（MH1..MH4_KEEP，R=118mil） |
| M3 安装孔 | MH1(197,3740)、MH2(3740,3740)、MH3(1137,197)、MH4(2800,197)，Ø126mil 非金属化 |
| 板框 | R2mm（78.740157mil）圆角，polyline layer=11 |
| DRC / 飞线 | 全部 0 / 0（零长伪飞线不计） |

## 2. 关键摆位
| 器件 | 位置 (mil) | 朝向/备注 |
|---|---|---|
| J1 DC 座 | (427,560) | 开口朝左，贴左边 |
| J2 接线端子 | (101,1150), rot=90 | 进线口朝左；pin1 (101,1051.6)、pin2 (101,1248.4) |
| J3 Type-C | (3550,285) | 开口朝下，前缘伸出下边约 16mil；大焊盘 A4B9(3455.5,382.4)、B4A9(3644.5,382.4)、A1B12(3424,382.4)、B1A12(3676,382.4) |
| R25 | (3420,660) | 为 J3 避让上移 310 |

## 3. 丝印标注
| 文本 | 位置 | 参数 |
|---|---|---|
| `1 +12V` (J1) | (588,640) | fs30 lw5 rot0 |
| `2 GND` (J1) | (270,782) | fs30 lw5 |
| `3 GND` (J1) | (402,350) | fs30 lw5 |
| `1 +12V` (J2) | (442,1082) | fs30 lw5 |
| `2 GND` (J2) | (442,1233) | fs30 lw5 |
| `VBUS : A4B9 B4A9` | (3768,320) | fs22 lw4 rot90 |
| `GND  : A1B12 B1A12` | (3794,320) | fs22 lw4 rot90 |
| `D+   : A6 B6` | (3820,320) | fs22 lw4 rot90 |
| `D-   : B7 A7` | (3846,320) | fs22 lw4 rot90 |
| `CC1 : A5  CC2 : B5` | (3872,320) | fs22 lw4 rot90 |
| 位号 J2 | (16,1362) rot0 | 从板外移入 |

## 4. 线宽与网络
`VIN_12V/12V_*/BUCK_SW/MOTOR1~2_P/N` 30；`LDO_IN/VBUS` 20；`BUCK_BOOT` 10；`+3V3` 8；信号 6；平面 `GND/+5V` 8（铺铜连通）。

## 5. 重布过滤规则（reroute_example.py 摘要）
- 整网删除：`USB_DP_CONN, USB_DM_CONN, USB_CC1, USB_CC2, VIN_12V`
- VBUS 删 cid 20/9001/−1；GND 删 cid 238/239 及旧 J3 SMD 短桩（y≈647.4→>800、x 3300..3800）；USB_DP_MCU 删 cid14；`+3V3` cid165 只保留主干到 via(3340,690)，删尾段。
- 额外删 PA2 cid122 底段（x∈[1720,1950], y∈[2310,2640], layer1），给 U3.47 扇出过孔让位，重布。
- 重布顺序：J3 细间距扇出 → J3 GND 短桩 → CC1/CC2/DM/DP → VIN(J1→F1, J2→F1) → VBUS → 其余 USB → USB_DP_MCU(R25→R24) → +3V3(R25→虚拟端点) → GND 短桩(C26/R22) → U3.23/U3.47 补孔 → PA2 重布。
- 输出 `route_result_v8.json`：**1431 segs / 270 vias / fails 0**；validate 五项 0；conn_check split 0。

## 6. 导出校验（最终）
- Gerber zip 393,797 B，17 个文件，`testzip()=None`；GKO 首点 `X200000Y0D02*`（2.000mm）圆角；NPTH 4 个 Ø3.2004mm 孔。
- BOM `PCB_开发板_BOM.xlsx`、坐标 `PCB_开发板_坐标_PickPlace.xlsx` 均已覆盖为最新；目录里可能残留 `_最新` 副本（内容相同）。

## 7. 本案例相关的 skill 文件
- `scripts/modify_geom.py`：结构件摆位改几何（含 POLYGON 正确变换）。
- `scripts/push_gen.py`：生成推送 JS（00_moves / 10_lines / 20_vias）。
- `scripts/router.py` + `pcbgeo.py`：A* 布线器与栅格几何库。
- `scripts/validate.py` / `conn_check.py`：五项几何校验 / 连通性校验。
- `cases/dual-motor-devboard/reroute_example.py`：重布脚本范例（依赖原 `route_main.py`、`route_result_final3_bak.json`，迁移时需替换）。
