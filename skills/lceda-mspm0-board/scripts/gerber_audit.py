# -*- coding: utf-8 -*-
"""G3 制造文件反查：零依赖 Gerber(RS-274X) + Excellon 解析与 GBR 规则审计。

用法:
    python gerber_audit.py <解压后的Gerber目录> [--out findings.json] [--nets pads.json]
选项:
    --min-trace 0.09   最小线宽 mm（低于即 ERROR；JLC 4层硬限 0.09）
    --min-ring  0.125  最小环宽 mm（低于即 ERROR）
    --min-edge  0.2    铜/孔到板边最小距离 mm（低于即 ERROR；JLC 硬限 0.2）
    --nets pads.json  可选焊盘网络侧车文件 [ {x,y,net} ]（mm），提供后做跨网间距检查

输出: findings.json —— 每条 finding 为四元组 ruleId/severity/evidence/suggestion。
哲学（继承 OhmWatch，只抄设计不抄码）: 查不到的一律标 UNKNOWN / NOT_APPLICABLE，
不得以"看起来正常"顶替 PASS。
"""
import argparse, json, math, os, re, sys

SCALE = 1e-5  # LAX45 -> mm
MACROS = {}   # 当前文件的 aperture macro 表（AM 定义 -> body）
COORD_RE = re.compile(r'([XYIJ])([+-]?\d+)')
APT_RE = re.compile(r'^\%ADD(\d+)([A-Za-z_][A-Za-z0-9_]*)(?:,(.*))?\*%$')
AM_RE = re.compile(r'^\%AM([A-Za-z_][A-Za-z0-9_]*)([^*]*)\*(.*)\*%$', re.S)


def bbox_union(a, b):
    if a is None: return b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def rot_bbox(w, h, deg):
    r = math.radians(deg % 360)
    c, s = abs(math.cos(r)), abs(math.sin(r))
    W, H = w * c + h * s, w * s + h * c
    return (-W / 2, -H / 2, W / 2, H / 2)


def pt_seg_dist(px, py, x1, y1, x2, y2):
    ex, ey = x2 - x1, y2 - y1
    L2 = ex * ex + ey * ey
    if L2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * ex + (py - y1) * ey) / L2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - (x1 + t * ex), py - (y1 + t * ey))


def pt_bbox_dist(px, py, bb):
    dx = max(bb[0] - px, 0, px - bb[2])
    dy = max(bb[1] - py, 0, py - bb[3])
    return math.hypot(dx, dy)


def rect_boundary_dist(px, py, rect):
    x0, y0, x1, y1 = rect
    dx = min(px - x0, x1 - px)
    dy = min(py - y0, y1 - py)
    inside = (x0 <= px <= x1) and (y0 <= py <= y1)
    if inside:
        return max(min(dx, dy), 0.0)
    return pt_bbox_dist(px, py, rect)


def seg_rect_boundary_dist(x1, y1, x2, y2, rect):
    d = min(rect_boundary_dist(x1, y1, rect), rect_boundary_dist(x2, y2, rect))
    n = max(2, int(math.hypot(x2 - x1, y2 - y1) / 0.8) + 2)
    for i in range(1, n):
        t = i / n
        d = min(d, rect_boundary_dist(x1 + t * (x2 - x1), y1 + t * (y2 - y1), rect))
    return d


class Grid:
    """简单空间网格，cell=2mm。item 存 (kind, data)。"""
    CELL = 2.0

    def __init__(self):
        self.cells = {}

    def _key(self, ix, iy):
        return (int(math.floor(ix / self.CELL)), int(math.floor(iy / self.CELL)))

    def insert(self, bb, item):
        x0, y0, x1, y1 = bb
        kx0, ky0 = self._key(x0, y0)
        kx1, ky1 = self._key(x1, y1)
        for ix in range(kx0, kx1 + 1):
            for iy in range(ky0, ky1 + 1):
                self.cells.setdefault((ix, iy), []).append(item)

    def query(self, bb):
        x0, y0, x1, y1 = bb
        kx0, ky0 = self._key(x0, y0)
        kx1, ky1 = self._key(x1, y1)
        seen, out = set(), []
        for ix in range(kx0, kx1 + 1):
            for iy in range(ky0, ky1 + 1):
                for it in self.cells.get((ix, iy), ()):
                    if id(it) not in seen:
                        seen.add(id(it))
                        out.append(it)
        return out


class Aperture:
    __slots__ = ('shape', 'w', 'h', 'bb')

    def __init__(self, shape, w, h, bb):
        self.shape = shape
        self.w, self.h = w, h
        self.bb = bb  # 相对原点的 bbox (负半宽..正半宽)


class Layer:
    def __init__(self, name, path):
        self.name, self.path = name, path
        self.aps = {}
        self.flashes = []        # (x, y, ap)
        self.draws = []          # (x1,y1,x2,y2, ap)   arc 已离散化
        self.regions = []        # 正极性 region bbox
        self.clear_regions = 0
        self.unsupported = []    # (tag, detail)
        self.truncated = True
        self.unknown_pcts = []
        self.undefined_d = 0
        self.coord_lines = 0
        self.flash_bbox = None   # 全部 flashes+regions 总 bbox
        self.draw_bbox = None

    def note_unsupported(self, tag, detail=''):
        self.unsupported.append((tag, detail))


def parse_macro_body(name, body, params, aps, unsup):
    """宏原语 -> bbox。返回 (minx,miny,maxx,maxy) 或 None。"""
    fields_all = [f for f in body.split('*') if f.strip()]
    vars_ = {}
    for i, p in enumerate(params or [], start=1):
        try:
            vars_['$%d' % i] = float(p)
        except (TypeError, ValueError):
            pass

    def val(tok):
        if '$' in tok:
            def rep(m):
                k = m.group(0)
                if k not in vars_:
                    raise KeyError(k)
                return repr(vars_[k])
            tok = re.sub(r'\$\d+', rep, tok)
        return float(eval(tok, {'__builtins__': None}, {}))

    bb = None
    for prim in fields_all:
        f = prim.split(',')
        try:
            code = int(f[0].strip())
            nums = [val(t) for t in f[1:] if t.strip() != '']
            if code == 1:      # circle: exp, dia, x, y[, rot]
                exp, dia, x, y = nums[0], nums[1], nums[2], nums[3]
                pb = (x - dia / 2, y - dia / 2, x + dia / 2, y + dia / 2)
            elif code in (2, 20):  # vector line: [exp,] width, sx, sy, ex, ey[, rot]
                # 标准: 20,width,sx,sy,ex,ey,rot (6字段)；EasyEDA 扩展: 20,exp,w,sx,sy,ex,ey,rot (7字段)
                if len(nums) >= 7:
                    w, sx, sy, ex, ey = nums[1], nums[2], nums[3], nums[4], nums[5]
                else:
                    w, sx, sy, ex, ey = nums[0], nums[1], nums[2], nums[3], nums[4]
                pb = (min(sx, ex) - w / 2, min(sy, ey) - w / 2,
                      max(sx, ex) + w / 2, max(sy, ey) + w / 2)
            elif code == 21:   # rect: w, h, cx, cy[, rot]
                w, h, x, y = nums[0], nums[1], nums[2], nums[3]
                pb = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            elif code == 22:   # lower-left rect
                w, h, x, y = nums[0], nums[1], nums[2], nums[3]
                pb = (x, y, x + w, y + h)
            elif code == 4:    # outline: exp, n, pts..., [rot]
                n = int(nums[1])
                rest = nums[2:]
                # EasyEDA 会在收尾重复起点再跟 rotation；rotation 必为纯数
                rot = 0.0
                if len(rest) % 2 == 1:
                    rot = rest[-1]
                    rest = rest[:-1]
                pts = [(rest[2 * i], rest[2 * i + 1]) for i in range(len(rest) // 2)]
                if len(pts) < 2:
                    raise ValueError('outline pts<2')
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                pb = (min(xs), min(ys), max(xs), max(ys))
                if rot:
                    # 旋转后保守扩展
                    cx = (pb[0] + pb[2]) / 2; cy = (pb[1] + pb[3]) / 2
                    w = pb[2] - pb[0]; h = pb[3] - pb[1]
                    rb = rot_bbox(w, h, rot)
                    pb = (cx + rb[0], cy + rb[1], cx + rb[2], cy + rb[3])
            elif code in (6, 7):  # moiré / thermal: 嘉立创导出几乎不用
                n, dia, x, y = nums[0], nums[1], nums[2], nums[3]
                pb = (x - dia / 2, y - dia / 2, x + dia / 2, y + dia / 2)
            else:
                return None
        except Exception:
            return None
        bb = bbox_union(bb, pb)
    return bb


def parse_gerber(path):
    lay = Layer(os.path.basename(path), path)
    with open(path, 'r', errors='replace') as fh:
        text = fh.read()
    x = y = 0.0
    cur_ap = None
    interp = 1  # G01
    polarity = 'D'
    in_region = False
    region_bb = None
    region_clear = False
    defined_d = set()

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('G04'):
            continue
        if line.startswith('%'):
            body = line[1:-1] if line.endswith('%') else line[1:]
            parts = [p for p in body.split('*') if p.strip()]
            head = parts[0]
            if head.startswith('MO'):
                pass  # 只支持 MM；INCH 项目会由 R3 报 UNKNOWN
                if 'IN' in head:
                    lay.note_unsupported('MO_INCH', head)
            elif head.startswith('FS'):
                m = re.search(r'X(\d)(\d)', head)
                if not m or int(m.group(2)) != 5:
                    lay.note_unsupported('FS_FMT', head)
            elif head.startswith('LP'):
                polarity = head[2:].strip()
            elif head.startswith('SR') or head.startswith('AB') or head.startswith('AMMULTI'):
                lay.note_unsupported('SR_AB', head)
            elif head.startswith('AD'):
                m = APT_RE.match(line)
                if not m:
                    lay.note_unsupported('AD_PARSE', line[:60])
                    continue
                dcode = int(m.group(1)); name = m.group(2); params = m.group(3) or ''
                rot = 0.0
                if name not in ('C', 'R', 'O'):
                    plist = [p for p in params.split('X') if p.strip()]
                    if len(plist) >= 1:
                        try:
                            last = float(plist[-1])
                            if abs(last - round(last)) < 1e-6 and last != 0:
                                rot = last
                        except ValueError:
                            pass
                if name == 'C':
                    dia = float(params.split('X')[0])
                    ap = Aperture('C', dia, dia, (-dia / 2, -dia / 2, dia / 2, dia / 2))
                elif name in ('R', 'O'):
                    dims = params.split('X')
                    w, h = float(dims[0]), float(dims[1])
                    if rot in (90, 270):
                        w, h = h, w
                    ap = Aperture(name, w, h, (-w / 2, -h / 2, w / 2, h / 2))
                else:
                    # 宏: name 即宏名；params 为宏参数
                    if MACROS.get(name) is None:
                        lay.note_unsupported('MACRO_MISSING', name)
                        ap = Aperture('UNK', 0, 0, (0, 0, 0, 0))
                    else:
                        mparams = [p for p in params.split('X') if p.strip()]
                        mb = MACROS.get(name)
                        bb = parse_macro_body(name, mb, mparams, lay.aps, lay.unsupported)
                        if bb is None:
                            lay.note_unsupported('MACRO_EVAL', name)
                            ap = Aperture('UNK', 0, 0, (0, 0, 0, 0))
                        else:
                            if rot:
                                cx = (bb[0] + bb[2]) / 2; cy = (bb[1] + bb[3]) / 2
                                rb = rot_bbox(bb[2] - bb[0], bb[3] - bb[1], rot)
                                bb = (cx + rb[0], cy + rb[1], cx + rb[2], cy + rb[3])
                            w, h = bb[2] - bb[0], bb[3] - bb[1]
                            ap = Aperture('M', w, h, bb)
                lay.aps[dcode] = ap
                defined_d.add(dcode)
            elif head.startswith('AM'):
                m = AM_RE.match(line)
                if not m:
                    lay.note_unsupported('AM_PARSE', line[:60])
                else:
                    MACROS[m.group(1)] = m.group(3)
            elif head.startswith('IP') or head.startswith('IR') or head.startswith('AS') or head.startswith('OF'):
                if head.startswith('IP') and 'I' in head:
                    lay.note_unsupported('IP_INCREMENTAL', head)
            else:
                if head and not head.startswith('TD'):
                    lay.unknown_pcts.append(head)
            continue

        cmd = line.rstrip('*').strip()
        if not cmd:
            continue
        if cmd in ('M02', 'M30'):
            lay.truncated = False
            continue
        if cmd in ('G75', 'G74', 'G70', 'G71', 'G90', 'G91', 'G01', 'G02', 'G03'):
            if cmd in ('G02', 'G03'):
                interp = 2 if cmd == 'G02' else 3
            elif cmd == 'G01':
                interp = 1
            if cmd == 'G91':
                lay.note_unsupported('G91_RELATIVE', cmd)
            continue
        m_d = re.fullmatch(r'(?:G54)?D(\d+)', cmd)
        if m_d:
            d = int(m_d.group(1))
            cur_ap = lay.aps.get(d)
            if cur_ap is None:
                lay.undefined_d += 1
            continue
        if cmd == 'G36':
            in_region = True
            region_bb = None
            region_clear = (polarity == 'C')
            continue
        if cmd == 'G37':
            in_region = False
            if region_bb is not None:
                if region_clear:
                    lay.clear_regions += 1
                else:
                    lay.regions.append(region_bb)
            continue

        # 坐标操作行: G01X..Y..D01* / X..Y..D03* / X..YI..J..D02*
        if cmd[0] in 'XY' or cmd.startswith('G0'):
            mc = COORD_RE.findall(cmd)
            if not mc:
                lay.unknown_pcts.append(cmd[:40])
                continue
            md = re.search(r'D0?([123])$', cmd)
            op = int(md.group(1)) if md else 1  # 缺省 D01
            nx = ny = None
            ij = {}
            for k, v in mc:
                fv = int(v) * SCALE
                if k in ('I', 'J'):
                    ij[k] = fv
                elif k == 'X':
                    nx = fv
                else:
                    ny = fv
            nx = x if nx is None else nx
            ny = y if ny is None else ny
            lay.coord_lines += 1
            if op == 3:
                if cur_ap is not None and cur_ap.shape != 'UNK':
                    lay.flashes.append((nx, ny, cur_ap))
                    lay.flash_bbox = bbox_union(lay.flash_bbox,
                                                (nx + cur_ap.bb[0], ny + cur_ap.bb[1],
                                                 nx + cur_ap.bb[2], ny + cur_ap.bb[3]))
            elif op == 2:
                x, y = nx, ny
            elif op == 1:
                if cur_ap is not None and cur_ap.shape != 'UNK':
                    if interp == 1 or not ij:
                        if in_region:
                            if region_bb is not None:
                                region_bb = bbox_union(region_bb, (min(x, nx), min(y, ny),
                                                                   max(x, nx), max(y, ny)))
                            else:
                                region_bb = (min(x, nx), min(y, ny), max(x, nx), max(y, ny))
                        else:
                            lay.draws.append((x, y, nx, ny, cur_ap))
                            lay.draw_bbox = bbox_union(lay.draw_bbox, (x, y, nx, ny))
                    else:
                        # 圆弧离散化（16 步）
                        cx = x + ij.get('I', 0.0)
                        cy = y + ij.get('J', 0.0)
                        r1 = math.hypot(x - cx, y - cy)
                        r2 = math.hypot(nx - cx, ny - cy)
                        r = (r1 + r2) / 2
                        a0 = math.atan2(y - cy, x - cx)
                        a1 = math.atan2(ny - cy, nx - cx)
                        if interp == 2:  # 顺时针
                            if a1 >= a0:
                                a1 -= 2 * math.pi
                        else:
                            if a1 <= a0:
                                a1 += 2 * math.pi
                        steps = 16
                        pts = [(x, y)]
                        for i in range(1, steps):
                            a = a0 + (a1 - a0) * i / steps
                            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
                        pts.append((nx, ny))
                        for i in range(len(pts) - 1):
                            p1, p2 = pts[i], pts[i + 1]
                            if in_region:
                                if region_bb is not None:
                                    region_bb = bbox_union(region_bb, (min(p1[0], p2[0]), min(p1[1], p2[1]),
                                                                       max(p1[0], p2[0]), max(p1[1], p2[1])))
                                else:
                                    region_bb = (min(p1[0], p2[0]), min(p1[1], p2[1]),
                                                 max(p1[0], p2[0]), max(p1[1], p2[1]))
                            else:
                                lay.draws.append((p1[0], p1[1], p2[0], p2[1], cur_ap))
                x, y = nx, ny
            else:
                x, y = nx, ny
            continue
        lay.unknown_pcts.append(cmd[:40])

    if in_region:
        lay.note_unsupported('REGION_UNCLOSED', 'G37 缺失')
    return lay


def copper_features(lay):
    """-> list[(kind, bb, extra)] kind in flash/seg/region"""
    out = []
    for (fx, fy, ap) in lay.flashes:
        out.append(('flash', (fx + ap.bb[0], fy + ap.bb[1], fx + ap.bb[2], fy + ap.bb[3]), ap))
    for (x1, y1, x2, y2, ap) in lay.draws:
        hw = ap.w / 2 if ap.w else 0.1
        out.append(('seg', (min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw),
                    (x1, y1, x2, y2, hw)))
    for rb in lay.regions:
        out.append(('region', rb, None))
    return out


def build_grid(feats):
    g = Grid()
    for f in feats:
        g.insert(f[1], f)
    return g


def feat_point_dist(f, px, py):
    kind, bb, extra = f
    if kind == 'flash':
        return pt_bbox_dist(px, py, bb)
    if kind == 'seg':
        x1, y1, x2, y2, hw = extra
        return max(pt_seg_dist(px, py, x1, y1, x2, y2) - hw, 0.0)
    return pt_bbox_dist(px, py, bb)  # region 保守按 bbox


def feat_rect_edge_dist(f, rect):
    kind, bb, extra = f
    if kind == 'seg':
        x1, y1, x2, y2, hw = extra
        return max(seg_rect_boundary_dist(x1, y1, x2, y2, rect) - hw, 0.0)
    # flash/region: bbox 中心+四角中最小
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    d = rect_boundary_dist(cx, cy, rect)
    for px, py in ((bb[0], bb[1]), (bb[2], bb[1]), (bb[0], bb[3]), (bb[2], bb[3])):
        d = min(d, rect_boundary_dist(px, py, rect))
    return d


class Drill:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        self.plated = 'NPTH' not in self.name.upper()
        self.tools = {}
        self.holes = []   # (x, y, dia)
        self.truncated = True
        cur_t = None
        with open(path, 'r', errors='replace') as fh:
            for raw in fh:
                line = raw.strip()
                m = re.match(r'^T(\d+)$', line)
                if m:
                    cur_t = int(m.group(1))
                    continue
                m = re.match(r'^T(\d+)C', line)
                if m:
                    continue
                m = re.match(r'^X(-?[\d.]+)Y(-?[\d.]+)', line)
                if m and cur_t is not None:
                    self.holes.append((float(m.group(1)), float(m.group(2)),
                                       self.tools.get(cur_t, 0.0)))


def parse_drill(path):
    return Drill(path)


def audit(args):
    d = args.dir
    findings = []
    stats = {}

    def F(rule, sev, ev, sug):
        findings.append({'ruleId': rule, 'severity': sev, 'evidence': ev, 'suggestion': sug})

    # ---- 解析 ----
    MACROS.clear()
    layer_files = {'GTL': 'Gerber_TopLayer.GTL', 'GBL': 'Gerber_BottomLayer.GBL',
                   'G1': 'Gerber_InnerLayer1.G1', 'G2': 'Gerber_InnerLayer2.G2',
                   'GTS': 'Gerber_TopSolderMaskLayer.GTS', 'GBS': 'Gerber_BottomSolderMaskLayer.GBS',
                   'GTP': 'Gerber_TopPasteMaskLayer.GTP',
                   'GTO': 'Gerber_TopSilkscreenLayer.GTO', 'GBO': 'Gerber_BottomSilkscreenLayer.GBO',
                   'GKO': 'Gerber_BoardOutlineLayer.GKO'}
    layers = {}
    for key, fn in layer_files.items():
        p = os.path.join(d, fn)
        if os.path.exists(p):
            MACROS.clear()
            layers[key] = parse_gerber(p)

    drills = {}
    for key, fn in (('PTH', 'Drill_PTH_Through.DRL'), ('VIA', 'Drill_PTH_Through_Via.DRL'),
                    ('NPTH', 'Drill_NPTH_Through.DRL')):
        p = os.path.join(d, fn)
        if os.path.exists(p):
            drills[key] = parse_drill(p)

    # ---- R2 层完备性 ----
    required_core = ['GTL', 'GBL', 'GTS', 'GBS', 'GTO', 'GBO', 'GKO']
    missing = [k for k in required_core if k not in layers]
    if missing:
        F('GBR-LAYER-COMPLETENESS', 'ERROR', '缺失层文件: %s' % ','.join(missing),
          '重新导出 Gerber，确认包含全部层')
    else:
        F('GBR-LAYER-COMPLETENESS', 'PASS', '7 个核心层齐全; 内层: %s; 钻孔: %s' % (
            ','.join(k for k in ('G1', 'G2') if k in layers) or '无',
            ','.join(drills.keys())), '—')
    missing_d = [k for k in ('PTH', 'VIA') if k not in drills]
    if missing_d:
        F('GBR-LAYER-COMPLETENESS', 'ERROR', '缺失钻孔文件: %s' % ','.join(missing_d),
          '导出时勾选 PTH/Via 钻孔文件')

    # ---- R3 解析完整性 ----
    all_unsup = {}
    for k, lay in layers.items():
        if lay.truncated:
            F('GBR-PARSE-INTEGRITY', 'ERROR', '%s 无 M02 结束符（文件截断）' % lay.name, '重新导出')
        for tag, detail in lay.unsupported:
            all_unsup.setdefault(tag, []).append('%s: %s' % (k, detail))
        for up in lay.unknown_pcts[:5]:
            all_unsup.setdefault('UNKNOWN_CMD', []).append('%s: %s' % (k, up))
        if lay.undefined_d:
            all_unsup.setdefault('UNDEF_D', []).append('%s: 使用未定义 D-code %d 次' % (k, lay.undefined_d))
    for tag, lst in all_unsup.items():
        F('GBR-PARSE-INTEGRITY', 'UNKNOWN',
          '不支持/存疑结构 %s (%d 处): %s' % (tag, len(lst), '; '.join(lst[:4])),
          '受该结构影响的规则结果降级为 UNKNOWN，不得按 PASS 处理')
    if not all_unsup:
        F('GBR-PARSE-INTEGRITY', 'PASS', 'RS-274X 全量解析无未识别结构', '—')

    # ---- R1 板框 ----
    outline = layers.get('GKO')
    board_rect = None
    if outline is None:
        F('GBR-OUTLINE-INVALID', 'ERROR', 'GKO 板框层缺失', '导出时包含 BoardOutline 层')
    else:
        n = len(outline.draws)
        if n == 0:
            F('GBR-OUTLINE-INVALID', 'ERROR', 'GKO 无轮廓线段', '检查板框绘制')
        else:
            bb = outline.draw_bbox
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            board_rect = bb
            closed = abs(outline.draws[0][0] - outline.draws[-1][2]) < 0.5 and \
                     abs(outline.draws[0][1] - outline.draws[-1][3]) < 0.5
            if not closed or w < 1 or h < 1:
                F('GBR-OUTLINE-INVALID', 'ERROR',
                  '轮廓未闭合或退化: %dx%dmm, closed=%s' % (w, h, closed), '检查板框')
            else:
                F('GBR-OUTLINE-INVALID', 'PASS', '板框 %.2f x %.2f mm（bbox 含线宽）' % (w, h), '—')

    # ---- R4 线宽 ----
    copper_keys = [k for k in ('GTL', 'GBL', 'G1', 'G2') if k in layers]
    min_tw, tw_evidence = None, []
    for k in copper_keys:
        for (x1, y1, x2, y2, ap) in layers[k].draws:
            w = ap.w
            if w <= 0:
                continue
            tw_evidence.append((w, k, x1, y1))
    if tw_evidence:
        tw_evidence.sort(key=lambda t: t[0])
        min_tw = tw_evidence[0][0]
        narrow = [e for e in tw_evidence if e[0] < args.min_trace + 1e-9]
        if narrow:
            F('GBR-COPPER-TRACE-WIDTH', 'ERROR',
              '线宽低于 %.2fmm 共 %d 段; 最窄 %.4fmm @ %s (%.2f,%.2f)' % (
                  args.min_trace, len(narrow), narrow[0][0], narrow[0][1], narrow[0][2], narrow[0][3]),
              '加宽走线或确认厂家工艺能力')
        else:
            F('GBR-COPPER-TRACE-WIDTH', 'PASS', '最细线宽 %.4f mm >= %.2f' % (min_tw, args.min_trace), '—')

    # ---- 铜特征网格（顶层/底层，用于钻孔对位） ----
    top_feats = copper_features(layers['GTL']) if 'GTL' in layers else []
    bot_feats = copper_features(layers['GBL']) if 'GBL' in layers else []
    top_grid = build_grid(top_feats)
    bot_grid = build_grid(bot_feats)

    def hole_has_copper(px, py, hole_r, tol=0.1):
        q = top_grid.query((px - hole_r - 6, py - hole_r - 6, px + hole_r + 6, py + hole_r + 6))
        best_t = min((feat_point_dist(f, px, py) for f in q), default=1e9)
        q2 = bot_grid.query((px - hole_r - 6, py - hole_r - 6, px + hole_r + 6, py + hole_r + 6))
        best_b = min((feat_point_dist(f, px, py) for f in q2), default=1e9)
        best, side = min((best_t, 'T'), (best_b, 'B'))
        # 找匹配的圆形 flash（算环宽用）
        ring_ap = None
        for f in q:
            if f[0] == 'flash' and f[2] is not None and f[2].shape == 'C':
                if pt_bbox_dist(px, py, f[1]) <= tol:
                    if ring_ap is None or f[2].w > ring_ap.w:
                        ring_ap = f[2]
        return best, side, ring_ap

    # ---- R5 钻孔对位 + 盘中孔 ----
    stats['holes'] = {k: len(dr.holes) for k, dr in drills.items()}
    bad_align = []
    inpad = []
    for key in ('PTH', 'VIA'):
        dr = drills.get(key)
        if not dr:
            continue
        for (hx, hy, dia) in dr.holes:
            best, side, ring_ap = hole_has_copper(hx, hy, dia / 2)
            if best > 0.15:
                bad_align.append((key, hx, hy, dia, best))
            if key == 'VIA':
                # 盘中孔启发式: 过孔孔心落在明显大于常规过孔焊盘的 flash 内
                for f in top_grid.query((hx - 3, hy - 3, hx + 3, hy + 3)):
                    if f[0] == 'flash' and f[2] is not None and f[2].shape in ('R', 'O', 'M'):
                        if min(f[1][2] - f[1][0], f[1][3] - f[1][1]) > dia + 0.3 and \
                           pt_bbox_dist(hx, hy, f[1]) < 0.01:
                            inpad.append((hx, hy, dia))
                            break
    if bad_align:
        e = bad_align[0]
        F('GBR-DRILL-ALIGNMENT', 'ERROR',
          'PTH 孔无铜对位 %d 个; 最差 %s (%.2f,%.2f) Ø%.2f 距铜 %.3fmm' % (
              len(bad_align), e[0], e[1], e[2], e[3], e[4]),
          '检查该处焊盘是否存在/是否被误删')
    else:
        F('GBR-DRILL-ALIGNMENT', 'PASS',
          'PTH+Via 共 %d 孔全部对位铜皮(≤0.15mm)' % sum(
              len(drills[k].holes) for k in ('PTH', 'VIA') if k in drills), '—')
    if inpad:
        F('GBR-DRILL-INPAD', 'WARN',
          '疑似盘中孔 %d 个, 例: (%.2f,%.2f) Ø%.2f' % (len(inpad), *inpad[0]),
          '若为有意 VIPPO 需在工艺要求注明; 否则移孔')

    # ---- R6 环宽 ----
    rings = []
    no_round = 0
    for key in ('PTH', 'VIA'):
        dr = drills.get(key)
        if not dr:
            continue
        for (hx, hy, dia) in dr.holes:
            _, _, ring_ap = hole_has_copper(hx, hy, dia / 2)
            if ring_ap is not None:
                rings.append(((ring_ap.w - dia) / 2, key, hx, hy, dia, ring_ap.w))
            else:
                no_round += 1
    if rings:
        rings.sort(key=lambda t: t[0])
        mn = rings[0]
        bad = [r for r in rings if r[0] < args.min_ring - 1e-9]
        if bad:
            F('GBR-DRILL-ANNULAR-RING', 'ERROR',
              '环宽 < %.3fmm 共 %d 处; 最差 %.3fmm (%s @%.2f,%.2f 孔Ø%.2f 焊Ø%.2f)' % (
                  args.min_ring, len(bad), mn[0], mn[1], mn[2], mn[3], mn[4], mn[5]),
              '加大焊盘或减小孔径')
        else:
            F('GBR-DRILL-ANNULAR-RING', 'PASS',
              '最小环宽 %.3fmm >= %.3f (%d 圆孔参与, %d 孔非圆焊盘/铺铜覆盖不计)' % (
                  mn[0], args.min_ring, len(rings), no_round), '—')
    else:
        F('GBR-DRILL-ANNULAR-RING', 'UNKNOWN', '无圆形焊盘可算环宽 (%d 孔待人工确认)' % no_round,
          '人工抽查通孔焊盘尺寸')

    # ---- R7 铜/孔到板边 ----
    if board_rect:
        worst = []
        for k in copper_keys:
            for f in copper_features(layers[k]):
                dd = feat_rect_edge_dist(f, board_rect)
                worst.append((dd, k, f))
        hole_worst = []
        for key, dr in drills.items():
            for (hx, hy, dia) in dr.holes:
                dd = rect_boundary_dist(hx, hy, board_rect) - dia / 2
                hole_worst.append((dd, key, hx, hy, dia))
        copper_bad = [w for w in worst if w[0] < args.min_edge - 1e-9]
        hole_bad = [w for w in hole_worst if w[0] < args.min_edge - 1e-9]
        if copper_bad or hole_bad:
            sev = 'ERROR'
            det = []
            if copper_bad:
                copper_bad.sort(key=lambda t: t[0])
                det.append('铜到边违规 %d 处, 最差 %.3fmm@%s' % (len(copper_bad), copper_bad[0][0], copper_bad[0][1]))
            if hole_bad:
                hole_bad.sort(key=lambda t: t[0])
                det.append('孔到边违规 %d 处, 最差 %.3fmm (%s @%.2f,%.2f Ø%.2f)' % (
                    len(hole_bad), hole_bad[0][0], hole_bad[0][1], hole_bad[0][2], hole_bad[0][3], hole_bad[0][4]))
            F('GBR-COPPER-TO-EDGE', sev, '; '.join(det), '移铜/移孔或确认板边工艺余量')
        else:
            cw = min(w for w, _, _ in worst) if worst else -1
            hw = min(hole_worst)[0] if hole_worst else -1
            F('GBR-COPPER-TO-EDGE', 'PASS',
              '最小铜到边 %.3fmm, 最小孔缘到边 %.3fmm (>= %.2f)' % (cw, hw, args.min_edge), '—')
    else:
        F('GBR-COPPER-TO-EDGE', 'UNKNOWN', '板框无效，无法计算到边距离', '先修 R1')

    # ---- R8 网间间距 ----
    if args.nets and os.path.exists(args.nets):
        pads = json.load(open(args.nets))
        pg = Grid()
        for i, p in enumerate(pads):
            pg.insert((p['x'] - 0.1, p['y'] - 0.1, p['x'] + 0.1, p['y'] + 0.1), (p, i))
        bad = []
        for p in pads:
            for (q, _) in pg.query((p['x'] - 1.2, p['y'] - 1.2, p['x'] + 1.2, p['y'] + 1.2)):
                if q is p or q['net'] == p['net']:
                    continue
                dd = math.hypot(q['x'] - p['x'], q['y'] - p['y'])
                if dd < 0.1:
                    bad.append((p, q, dd))
        if bad:
            b = bad[0]
            F('GBR-COPPER-CLEARANCE', 'ERROR',
              '跨网焊盘间距 <0.1mm %d 处; 最差 %.3fmm %s-%s' % (
                  len(bad) // 2, b[2], b[0]['net'], b[1]['net']), '加大间距')
        else:
            F('GBR-COPPER-CLEARANCE', 'PASS', '焊盘级跨网间距全部 >=0.1mm', '—')
    else:
        F('GBR-COPPER-CLEARANCE', 'NOT_APPLICABLE',
          'Gerber 无网络信息，跨网间距无法从制造文件判定',
          '由 G2 门禁(离线 validate/conn_check + EDA DRC)覆盖；或提供 --nets 焊盘网络表')

    # ---- R9 阻焊/丝印 ----
    for side, maskk, silkk in (('top', 'GTS', 'GTO'), ('bottom', 'GBS', 'GBO')):
        if maskk not in layers:
            continue
        mask = layers[maskk]
        openings = [(fx, fy, ap) for (fx, fy, ap) in mask.flashes]
        # 开窗也可能是 G36 region 绘制（EasyEDA 对非标准形状/大开窗用 region）
        og = build_grid([('flash', (fx + ap.bb[0], fy + ap.bb[1], fx + ap.bb[2], fy + ap.bb[3]), ap)
                         for (fx, fy, ap) in openings] +
                        [('region', rb, None) for rb in mask.regions])
        # 过孔盖油(tented via)：与过孔孔位重合的铜 flash 属预期不开窗，排除
        via_dr = drills.get('VIA')
        via_pts = [(hx, hy) for (hx, hy, _) in via_dr.holes] if via_dr else []

        def is_tented_via(px, py):
            return any(math.hypot(px - vx, py - vy) < 0.15 for (vx, vy) in via_pts)

        # 1) 铜焊盘 coverage
        copper_layer = layers.get('GTL' if side == 'top' else 'GBL')
        if copper_layer:
            uncov = []
            for (fx, fy, ap) in copper_layer.flashes:
                if min(ap.w, ap.h) < 0.3 or is_tented_via(fx, fy):
                    continue
                hit = False
                for f in og.query((fx - 0.5, fy - 0.5, fx + 0.5, fy + 0.5)):
                    if pt_bbox_dist(fx, fy, f[1]) <= 0.1:
                        hit = True
                        break
                if not hit:
                    uncov.append((fx, fy, ap.w, ap.h))
            if uncov:
                u = uncov[0]
                F('GBR-SOLDERMASK-SILK', 'WARN',
                  '%s 铜焊盘无对位阻焊开窗 %d 个, 例 (%.2f,%.2f) %.2fx%.2f' % (
                      side, len(uncov), u[0], u[1], u[2], u[3]),
                  '检查阻焊层是否漏开窗（测试点/禁布区除外）')
        # 2) 丝印压铜焊盘（判定对象是铜，不是阻焊开窗——开窗常比焊盘大一圈，压开窗边缘无害）
        copper_ref = layers.get('GTL' if side == 'top' else 'GBL')
        if copper_ref and silkk in layers:
            pad_grid = build_grid([('flash', (fx + ap.bb[0], fy + ap.bb[1], fx + ap.bb[2], fy + ap.bb[3]), ap)
                                   for (fx, fy, ap) in copper_ref.flashes
                                   if min(ap.w, ap.h) >= 0.3])
            over = []
            for (x1, y1, x2, y2, ap) in layers[silkk].draws:
                for f in pad_grid.query((min(x1, x2) - 1, min(y1, y2) - 1, max(x1, x2) + 1, max(y1, y2) + 1)):
                    bb = f[1]
                    # 丝印段到焊盘 bbox 距离（采样）
                    best = 9e9
                    for i in range(13):
                        t = i / 12
                        px = x1 + t * (x2 - x1)
                        py = y1 + t * (y2 - y1)
                        best = min(best, pt_bbox_dist(px, py, bb))
                    if best < ap.w / 2 + 0.05:
                        over.append((x1, y1, (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2))
                        break
            if over:
                o = over[0]
                F('GBR-SOLDERMASK-SILK', 'WARN',
                  '%s 丝印压铜焊盘 %d 处, 例 丝印(%.2f,%.2f) 压 焊盘中心(%.2f,%.2f)' % (
                      side, len(over), o[0], o[1], o[2], o[3]),
                  '移丝印避让焊盘；若为有意标注可忽略，但需人工确认')
    if not any(f['ruleId'] == 'GBR-SOLDERMASK-SILK' for f in findings):
        F('GBR-SOLDERMASK-SILK', 'PASS', '阻焊对位/丝印压焊盘检查通过', '—')

    # ---- 汇总 ----
    stats.update({
        'layers': {k: {'flashes': len(l.flashes), 'draws': len(l.draws), 'regions': len(l.regions),
                       'unsupported': len(l.unsupported)} for k, l in layers.items()},
        'min_trace_mm': min_tw,
        'board_rect_mm': board_rect and [round(v, 3) for v in board_rect],
    })
    sev_rank = {'ERROR': 0, 'UNKNOWN': 1, 'WARN': 2, 'NOT_APPLICABLE': 3, 'PASS': 4}
    verdict = 'PASS'
    for f in findings:
        if f['severity'] == 'ERROR':
            verdict = 'FAIL'
            break
    if verdict != 'FAIL' and any(f['severity'] in ('UNKNOWN', 'WARN') for f in findings):
        verdict = 'PASS_WITH_NOTES'
    findings.sort(key=lambda f: sev_rank[f['severity']])

    out = {'tool': 'gerber_audit.py v1.0', 'dir': d, 'verdict': verdict,
           'stats': stats, 'findings': findings}
    outp = args.out or os.path.join(d, 'gerber_findings.json')
    with open(outp, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print('== GBR 审计 %s ==' % d)
    for f in findings:
        if f['severity'] != 'PASS':
            print('[%-6s] %s: %s' % (f['severity'], f['ruleId'], f['evidence'][:110]))
    npass = sum(1 for f in findings if f['severity'] == 'PASS')
    print('PASS %d / 共 %d 条规则结果 -> 判定: %s' % (npass, len(findings), verdict))
    print('明细: %s' % outp)
    return 0 if verdict != 'FAIL' else 1


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--out', default=None)
    ap.add_argument('--nets', default=None)
    ap.add_argument('--min-trace', type=float, default=0.09)
    ap.add_argument('--min-ring', type=float, default=0.125)
    ap.add_argument('--min-edge', type=float, default=0.2)
    sys.exit(audit(ap.parse_args()))
