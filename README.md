# lceda-ai-pcb-workflow

用 AI Agent（WorkBuddy 技能体系）驱动 **嘉立创EDA专业版（lceda-pro / EasyEDA Pro）** 完成 PCB 全流程的实操技能包 + 踩坑库 + 复盘文档。

> 实测可复现：原理图 → 桥接 → 布局 → 自研 A* 布线 → 回写 → 铺铜 → DRC/飞线闭环 → 电源加粗 → 丝印 → 机械孔/圆角 → Gerber/BOM/坐标导出。
> 已上板的 5 块板（4 层双电机驱动板 / STM32F103 双层板 / 粮仓 F407 拓展板 / 视觉障碍板 / 智能门锁板）全部做到 **DRC 空数组、飞线 0**。

## 仓库结构

```
.
├── README.md                        ← 本文件
├── docs/
│   ├── 01-操作说明-小安如何画原理图和PCB.md   ← ★ 核心说明：AI 怎么操作嘉立创
│   └── reviews/                     ← 复盘报告（HTML，浏览器打开）
│       ├── 原理图画法经验_2026-12-19/
│       ├── 双电机板_2026-12-16/
│       ├── 布线布局复盘/
│       ├── skill体系总结/
│       └── 2026-12-19-一站式V2复盘/
└── skills/
    ├── lceda-pcb-fullflow/          ← 主力：全流程实操 + 58 条踩坑真相源 + 布线器/丝印/加粗/导出脚本
    ├── lceda-layout-skill/          ← 规则红线库（线宽/间距/DFM/审板 + 内嵌原理图 G1 闸机脚本）
    ├── lceda-mspm0-board/           ← MSPM0 板速度版全流程 + gerber_audit.py
    ├── easyeda-cli-skill/           ← lceda-pro CLI 基础（检测/文档查询/Source API）
    ├── easyeda-enhanced-schematic-skill/ ← 原理图网表 fanout
    └── jlceda-pcb/                  ← 127 个类的完整 API 参考 + 桥接服务（派生自 easyeda-api，MIT）
```

## 读什么

| 你想干什么 | 先读 |
|---|---|
| 看 AI 到底怎么把板子画出来的 | `docs/01-操作说明-小安如何画原理图和PCB.md` |
| 接手一块新板，照流程做 | `skills/lceda-pcb-fullflow/SKILL.md`（阶段门禁 S0~S7） |
| 写 `eda.*` JS 脚本 | `skills/lceda-pcb-fullflow/references/eda-api-reference.md` |
| 踩坑了 / 想知道哪些坑会杀伤 | `skills/lceda-pcb-fullflow/references/pitfalls.md`（P-01~P-58） |
| 画原理图（风格/连线 SOP） | `schematic-style.md` + `s1-wiring-playbook.md` 同在 `references/` |
| 摆元器件 | `references/placement-guide.md` |
| 布线/逃逸/地策略 | `references/layout-routing-guide.md` |
| 丝印标注与避让 | `references/silk-placement-guide.md` + `scripts/silk/` |
| 完整 API 签名 | `skills/jlceda-pcb/`（官方 easyeda-api 派生） |

## 实测成绩（最终基线）

| 板 | 规格 | 规模 | 终态 |
|---|---|---|---|
| 双电机驱动/开发板 | 4 层 100×100 mm | 114 器件 | 1371 线 / 270 孔 / 4 铺铜 / DRC 0 / 飞线 0 |
| STM32F103prj1 | 双层 80×60 mm | 62 器件 | 475 线 / 20 孔 / 2 铺铜 / 34 丝印 / DRC `[]` |
| 粮仓 STM32F407 拓展板 | 双层 100×100 mm | 38 器件 209 焊盘（全 THT） | 324 线 / 35 孔 / 2 铺铜 / DRC `[]` |
| 视觉障碍板 | 双层 80×100 mm | 18 器件 114 焊盘 + 4 M3 | 141 线 / 5 孔 / 2 铺铜 / DRC `[]` |
| 智能门锁板 | 双层 100×100 mm | 28 器件 136 焊盘 | 242 线 / 19 孔 / 2 铺铜 / DRC `[]` |

> 另有 MSPM0G3507 电赛板（45×70 mm，47 器件）走到 S1~S3 完成、S4 布线失败复盘阶段，作为"布局决定布线"的反面教材记在复盘报告里。

## 环境前提

- 嘉立创EDA专业版桌面客户端（V4.x）
- 其自带 CLI 在 PATH：`lceda-pro invoke --session <SID> --code-file <x.js> --timeout <毫秒>`
- 离线几何/布线计算：Python 3（无第三方重依赖）
- 丝印截图裁切：Pillow

## 许可

- `skills/jlceda-pcb/` 派生自 [easyeda/easyeda-api-skill](https://github.com/easyeda/easyeda-api-skill)（MIT），保留其署名与上游版本号 1.1.36。
- 其余 skill / 文档为本仓库作者原创，未附 LICENSE，引用请注明出处。
