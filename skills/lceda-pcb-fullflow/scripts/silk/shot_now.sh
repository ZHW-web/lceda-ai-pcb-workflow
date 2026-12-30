#!/bin/bash
# shot_now.sh <SESSION> <PCB_UUID> <outname>
# 整板截图：invoke shot_pcb.js（zoomToBoardOutline + getCurrentRenderedAreaImage）→ 解码 b64 写 <outname>.png
# 注意：--timeout 单位是毫秒（写 60 会被当 60ms 立即超时）；PIL 解码用系统 Python（workbuddy 版无 PIL）
set -e
SID=${1:?session}
PCB=${2:?pcb uuid}
OUT=${3:-z}
python - "$SID" "$PCB" <<'PY'
import sys, json, re
sid, pcb = sys.argv[1], sys.argv[2]
src = open('shot_pcb.js', encoding='utf-8').read()
src = re.sub(r"const pcbUuid = '[^']+';", f"const pcbUuid = '{pcb}';", src)
open('shot_pcb_run.js', 'w', encoding='utf-8').write(src)
PY
MSYS_NO_PATHCONV=1 'C:/嘉立创PCB/lceda-pro/lceda-pro.exe' invoke --session "$SID" \
  --code-file shot_pcb_run.js --timeout 60000 > shot_cur.out 2>&1 || true
C:/Python314/python.exe - "$OUT" <<'PY'
import sys, json, base64
out = sys.argv[1]
s = open('shot_cur.out', encoding='utf-8', errors='replace').read()
d = json.loads(s[s.index('{'):])
v = d.get('value') or {}
if not v.get('b64'):
    print('SHOT FAIL', str(d)[:300]); raise SystemExit(2)
print('len', v.get('len'), 'err', v.get('ze'))
open(out + '.png', 'wb').write(base64.b64decode(v['b64']))
print('saved', out + '.png')
PY
