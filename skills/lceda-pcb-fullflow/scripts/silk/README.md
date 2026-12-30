# scripts/silk — 丝印标注工具（2026-12-25 定版）

配合 `references/silk-placement-guide.md` 使用。

| 文件 | 作用 |
|---|---|
| `shot_pcb.js` | lceda-pro JS：`zoomToBoardOutline()` + `getCurrentRenderedAreaImage()` → 返回 `{b64,len}` 整板 PNG（`__CLI__.args` 不需要参数；改 `pcbUuid`） |
| `shot_now.sh <SID> <PCB_UUID> <outname>` | 一条命令完成：改 pcbUuid → invoke（--timeout 60000 ms）→ 解码写 `<outname>.png`。依赖当前目录有 `shot_pcb.js` |
| `crop_calib.py <x0> <x1> <y0> <y1> out.png [src.png]` | 自动从紫红板框像素 bbox 标定坐标 → 裁剪指定 mil 矩形 → 3× 放大 + 100 mil 网格坐标标注，用于目检压字（用 `C:/Python314/python.exe` 跑，PIL 依赖） |
| `silk_build.js` | 丝印单一真相源模板：`const C=[[text,fs,x,y,align]]` 先删全部 String 再全建 → save → 返回 `{del,ok,err,total}` |

## 快捷流程
```bash
cd 板卡/<板>/work
# 1) 生成 C 表 → 写入 pcbNN_silk.js（基于 silk_build.js 替换 __C__ 与 pcbUuid）
# 2) 重建
MSYS_NO_PATHCONV=1 'C:/嘉立创PCB/lceda-pro/lceda-pro.exe' invoke --session $SID --code-file pcbNN_silk.js --timeout 60000
# 3) 截图 + 局部 3× 放大
bash <skill>/scripts/silk/shot_now.sh $SID $PCB z5
C:/Python314/python.exe <skill>/scripts/silk/crop_calib.py 2650 2950 960 1400 c_j2.png z5.png
# 4) 重跑 DRC 确认 []、ratTot 0
```

## 踩坑提醒
- 截图上沿走线的斜体网络名是画布叠加层（不是丝印）；不要太相信像素掩膜当障碍表（P-51 / P-52）。
- 标定不要写死，每次从板框 bbox 现算（P-58）。
- `--timeout` 是毫秒。
